"""정리 흐름: 파일 읽기 → 검색 준비 → AI 분석 → 완료. worker가 작업 큐에서 꺼내 실행한다."""
from __future__ import annotations

import logging
import time

from mars.domain.language import lang_of
from mars.domain.model import STEP_ANALYZE, STEP_CONVERT, STEP_INDEX, STEP_REINDEX, STEP_TRANSLATE, Item, Status, apply_analysis
from mars.domain import policies as P

from .context import Ports
from .ingest import Invalid, NotFound
from .ports import AiCall, AiLimitReached, AiUnavailable, Chunk, ConversionError, Job, Representation

CHUNK_CHARS = 600
log = logging.getLogger("mars.pipeline")
RETRY_TEMP_MS = 60_000
DEFAULT_LIMIT_WAIT_MS = 30 * 60_000

FAIL_MESSAGES = {
    "encrypted": "암호가 걸린 파일이라 열 수 없습니다",
    "corrupt": "파일을 끝까지 읽지 못했습니다",
    "unsupported": "아직 읽을 수 없는 형식이라 원본만 보관했습니다",
}


def make_chunks(item: Item, tokenize) -> list[Chunk]:
    """제목·요약·태그를 담은 0번 조각 + 본문(과 한국어 번역본)을 600자 안팎으로 나눈 조각."""
    head = " ".join(x for x in [item.title, item.doc_type if item.doc_type != "기타" else "", " ".join(item.tags),
                                item.summary_long] if x)
    texts = [head]
    buf = ""
    translated = [[p.strip() for p in item.translation.split("\n\n") if p.strip()]] if item.translation else []
    for page in list(item.pages) + translated:
        for para in page:
            if para == "TABLE":
                continue
            if len(buf) + len(para) > CHUNK_CHARS and buf:
                texts.append(buf.strip())
                buf = ""
            buf += para + "\n"
    if buf.strip():
        texts.append(buf.strip())
    return [Chunk(item.id, i, t, tokenize(t)) for i, t in enumerate(texts) if t.strip()]


def reindex(p: Ports, it: Item) -> None:
    chunks = make_chunks(it, p.tokenizer.nouns)
    try:
        vectors = p.embedder.embed([c.text for c in chunks]) if chunks else []
    except Exception:
        # 의미 모델(embedder)이 아직 준비되지 않았거나 꺼져 있어도 키워드 검색은 되게 한다
        log.warning("임베딩을 만들지 못해 키워드 색인만 만듭니다: %s", it.id)
        vectors = [None] * len(chunks)
    for c, v in zip(chunks, vectors):
        c.vector = v
    p.index.replace(it.id, chunks)


class ProcessJob:
    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, job: Job) -> None:
        if job.from_step == STEP_REINDEX:
            it = self.p.items.get(job.item_id)
            if it and not it.deleted and it.status in (Status.DONE, Status.WAITAI):
                reindex(self.p, it)
            self.p.jobs.done(job)
            return
        if job.from_step == STEP_TRANSLATE:
            from .translate import TranslateJob
            TranslateJob(self.p).execute(job)
            return
        it = self.p.items.get(job.item_id)
        if not it or it.deleted or it.same_name_of or it.status == Status.HELD:
            self.p.jobs.done(job)
            return
        step = job.from_step
        try:
            if step <= STEP_CONVERT:
                self._convert(it)
            rep_images = getattr(it, "_images", [])
            if step <= STEP_INDEX:
                self._index(it)
            self._analyze(it, rep_images, job)
        except ConversionError as e:
            msg = FAIL_MESSAGES.get(e.kind, str(e) or "파일을 읽지 못했습니다")
            it.fail("converting", e.kind, msg)
            self.p.items.save(it)
            self.p.jobs.done(job)
        except _Deferred:
            pass
        except Exception as e:  # 예상 못 한 오류는 실패로 남기고 다시 시도할 수 있게
            stage = it.status.value if it.status in (Status.CONVERTING, Status.INDEXING, Status.ANALYZING) else "converting"
            if it.status in (Status.CONVERTING, Status.INDEXING, Status.ANALYZING, Status.QUEUED):
                it.fail(stage, "temporary", f"처리 중 오류가 났습니다: {type(e).__name__}")
                self.p.items.save(it)
            self.p.jobs.done(job)
        # 같은 자료의 작업은 하나로 합쳐지므로, 기다리던 번역 요청은 정리가 끝난 뒤 다시 넣는다
        if it.status == Status.DONE and it.translation_status in ("queued", "waiting", "running"):
            self.p.jobs.push(it.id, STEP_TRANSLATE)
        self.p.changed(it.id)

    # ---- 단계 ----
    def _convert(self, it: Item) -> None:
        it.start(STEP_CONVERT)
        self.p.items.save(it)
        self.p.changed(it.id)
        if it.is_text:
            rep = Representation(P.pages_from_text(it.text))
        elif it.fmt in ("url", "yt"):
            rep = self.p.converter.convert(it.original_name.encode(), it.fmt, it.original_name)
        else:
            rep = self.p.converter.convert(self.p.blobs.get(it.sha256), it.fmt, it.original_name)
        it.pages = rep.pages or [[it.title]]
        if rep.title_hint and "title" not in it.overrides and it.fmt in ("url",):
            it.title = rep.title_hint[:P.MAX_TITLE]
        it._images = rep.images  # type: ignore[attr-defined]  # 이번 작업 안에서만 쓰는 값

    def _index(self, it: Item) -> None:
        it.start(STEP_INDEX)
        it.lang = lang_of(P.body_of(it))
        self.p.items.save(it)
        self.p.changed(it.id)
        self._reindex(it)

    def _reindex(self, it: Item) -> None:
        reindex(self.p, it)


    def _analyze(self, it: Item, images: list[bytes], job: Job) -> None:
        if it.ai_excluded:
            it.start(STEP_ANALYZE)
            if "summary_short" not in it.overrides:
                it.summary_short = "AI 분석을 쓰지 않은 자료입니다. 내 PC 안에서만 글자를 읽어 검색되게 했습니다."
                it.summary_long = it.summary_short
            it.confidence = 1.0 if "domain" in it.overrides else 0.0
            it.finish()
            self.p.items.save(it)
            self.p.jobs.done(job)
            return
        s = self.p.settings.load()
        now = self.p.clock.now()
        if s.ai_paused_until and now < s.ai_paused_until:
            it.wait_for_ai()
            self.p.items.save(it)
            self.p.jobs.later(job, s.ai_paused_until, STEP_ANALYZE)
            raise _Deferred()
        it.start(STEP_ANALYZE)
        self.p.items.save(it)
        self.p.changed(it.id)
        if not images and it.fmt == "jpg" and it.sha256 and self.p.blobs.exists(it.sha256):
            images = [self.p.blobs.get(it.sha256)]
        body = P.body_of(it)
        started = time.monotonic()
        try:
            a = self.p.ai.analyze(it.title, body, images, s.model_analyze)
        except AiLimitReached as e:
            resume = e.resume_at or now + DEFAULT_LIMIT_WAIT_MS
            s.ai_paused_until, s.last_limit_at = resume, now
            self.p.settings.save(s)
            self._log("analyze", s.model_analyze, started, False, "limit")
            it.wait_for_ai()
            self.p.items.save(it)
            self.p.jobs.later(job, resume, STEP_ANALYZE)
            self.p.events.publish("ai.paused", {"until": resume})
            raise _Deferred()
        except AiUnavailable as e:
            self._log("analyze", s.model_analyze, started, False, str(e)[:80])
            it.wait_for_ai()
            self.p.items.save(it)
            self.p.jobs.later(job, now + RETRY_TEMP_MS, STEP_ANALYZE)
            raise _Deferred()
        self._log("analyze", s.model_analyze, started, True)
        if s.ai_paused_until:
            s.ai_paused_until = None
            self.p.settings.save(s)
            self.p.events.publish("ai.resumed", {})
        apply_analysis(it, a)
        if it.doc_date is None:
            it.doc_date = it.saved_at
        # 이미지 판독 결과(요약)를 본문으로 남겨 검색되게 한다
        if it.fmt == "jpg" and (not it.pages or it.pages == [[it.title]]):
            it.pages = [[it.title, a.summary_long or a.summary_short]]
        it.finish()
        self.p.items.save(it)
        self._reindex(it)   # 요약·태그까지 검색되게
        self.p.jobs.done(job)

    def _log(self, task: str, model: str, started: float, ok: bool, note: str = "") -> None:
        self.p.ai_log.add(AiCall(self.p.clock.now(), task, model, int((time.monotonic() - started) * 1000), ok, note))


class _Deferred(Exception):
    """AI 한도 등으로 작업을 뒤로 미룸(실패 아님)."""


class RetryItem:
    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, item_id: str) -> Item:
        it = self.p.items.get(item_id)
        if not it:
            raise NotFound(item_id)
        if it.status != Status.FAILED:
            raise Invalid("실패한 자료만 다시 시도할 수 있어요")
        step = {"indexing": STEP_INDEX, "analyzing": STEP_ANALYZE}.get(it.fail_stage or "", STEP_CONVERT)
        it.requeue(retrying=True)
        self.p.items.save(it)
        self.p.jobs.push(it.id, step if it.pages else STEP_CONVERT)
        self.p.changed(it.id)
        return it


class RetryFailed:
    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self) -> int:
        n = 0
        for it in self.p.items.all():
            if it.status == Status.FAILED:
                RetryItem(self.p).execute(it.id)
                n += 1
        return n


class Reanalyze:
    """다시 분석: 직접 고친 값은 그대로 둔다."""

    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, ids: list[str]) -> int:
        n = 0
        for i in ids:
            it = self.p.items.get(i)
            if not it or it.deleted:
                continue
            if it.status == Status.FAILED:
                RetryItem(self.p).execute(i)
            elif it.status in (Status.DONE, Status.WAITAI):
                it.requeue()
                self.p.items.save(it)
                self.p.jobs.push(it.id, STEP_ANALYZE if it.pages else STEP_CONVERT)
            else:
                continue
            n += 1
        self.p.changed()
        return n


class ProbeAi:
    """진행 상황의 ‘지금 다시 시도’: 한도가 풀렸으면 AI 대기 자료를 바로 다시 돌린다."""

    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self) -> bool:
        ok = self.p.ai.probe()
        if ok:
            s = self.p.settings.load()
            s.ai_paused_until = None
            self.p.settings.save(s)
            for it in self.p.items.all():
                if it.status == Status.WAITAI:
                    self.p.jobs.cancel(it.id)
                    self.p.jobs.push(it.id, STEP_ANALYZE)
            self.p.events.publish("ai.resumed", {})
        return ok
