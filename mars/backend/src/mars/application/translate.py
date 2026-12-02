"""외국어 자료 번역(원할 때만)과 처리 대기 시간 예상.
- 언어는 정리할 때 AI 없이 알아 둔다(domain.language). 번역은 사용자가 누를 때만 Claude를 부른다.
- 긴 자료는 6,000자 안팎의 조각으로 나눠 차례로 번역하고, 조각마다 진행률을 알린다.
- AI 한도에 걸리면 끝난 조각은 두고 멈췄다가, 풀리면 남은 조각부터 이어 간다.
- 번역본은 원문과 따로 저장하고 검색 조각에 더해 한국어로도 찾게 한다."""
from __future__ import annotations

import math
import re
import time
from datetime import datetime, timedelta, timezone

from mars.domain.language import lang_of
from mars.domain.model import STEP_TRANSLATE, Item, Status
from mars.domain import policies as P

from .context import Ports
from .ingest import Invalid, NotFound
from .items import Download
from .ports import AiCall, AiLimitReached, AiUnavailable, Job

CHUNK_CHARS = 6000              # 번역 한 번에 보내는 글자 수
CONFIRM_CHARS = 30000           # 이보다 길면 화면에서 한 번 더 확인
DEFAULT_SEC_PER_CHUNK = 3.0     # 기록이 없을 때 예상: 조각마다 3초 + 1,000자마다 2.4초(시험 측정값)
DEFAULT_SEC_PER_CHAR = 0.0024
DEFAULT_JOB_SEC = 8.0           # 기록이 없을 때 자료 하나 정리 시간
CONVERT_SEC = 2.0               # 파일 읽기·검색 준비(내 PC)
LIMIT_WAIT_MS = 30 * 60_000


def source_text(it: Item) -> str:
    if it.is_text and it.text:
        return it.text
    return "\n\n".join(p for page in it.pages for p in page if p != "TABLE")


def split_for_translation(it: Item) -> list[str]:
    """문단을 모아 조각을 만든다. 한 문단이 너무 길면 문장·글자 단위로 자른다."""
    parts, buf = [], ""
    for para in re.split(r"\n\s*\n", source_text(it)):
        para = para.strip()
        if not para:
            continue
        pieces = [para]
        if len(para) > CHUNK_CHARS:
            pieces, cur = [], ""
            for sent in re.split(r"(?<=[.!?。！？])\s+|(?<=\n)", para):
                while len(sent) > CHUNK_CHARS:
                    pieces.append(sent[:CHUNK_CHARS])
                    sent = sent[CHUNK_CHARS:]
                if len(cur) + len(sent) > CHUNK_CHARS and cur:
                    pieces.append(cur)
                    cur = ""
                cur += sent + " "
            if cur.strip():
                pieces.append(cur.strip())
        for piece in pieces:
            if len(buf) + len(piece) > CHUNK_CHARS and buf:
                parts.append(buf.strip())
                buf = ""
            buf += piece + "\n\n"
    if buf.strip():
        parts.append(buf.strip())
    return parts


# ---------------- 예상 시간 ----------------
def _chars_of(note: str) -> int:
    m = re.match(r"(\d+)자", note or "")
    return int(m.group(1)) if m else 0


def _translate_rate(p: Ports) -> float:
    """글자당 걸리는 초. 최근 7일 번역 기록에서 호출마다 드는 고정 시간(약 3초)을 빼고 배운다.
    (고정 시간까지 글자 수로 나누면 짧은 자료 몇 개 뒤에 긴 자료의 예상이 3배쯤 부풀었다.)"""
    calls = [c for c in p.ai_log.since(p.clock.now() - 7 * 86_400_000)
             if c.task == "translate" and c.ok and _chars_of(c.note)]
    if len(calls) < 2:
        return DEFAULT_SEC_PER_CHAR
    work = sum(max(0.0, c.ms / 1000 - DEFAULT_SEC_PER_CHUNK) for c in calls)
    return max(0.0005, work / sum(_chars_of(c.note) for c in calls))


def translation_seconds(p: Ports, parts: list[str]) -> float:
    """조각마다 고정 시간 + 글자 수 × 글자당 시간."""
    return len(parts) * DEFAULT_SEC_PER_CHUNK + sum(len(x) for x in parts) * _translate_rate(p)


def avg_job_seconds(p: Ports) -> float:
    calls = [c for c in p.ai_log.since(p.clock.now() - 7 * 86_400_000) if c.task == "analyze" and c.ok]
    if len(calls) < 2:
        return DEFAULT_JOB_SEC
    return sum(c.ms for c in calls) / 1000 / len(calls) + CONVERT_SEC


def _ai_pause_left(p: Ports) -> float:
    s = p.settings.load()
    now = p.clock.now()
    return max(0.0, (s.ai_paused_until - now) / 1000) if s.ai_paused_until and s.ai_paused_until > now else 0.0


def processing_eta(p: Ports) -> dict:
    """정리 단계 막대의 ‘남은 시간’: 대기 작업 수 × 평균 정리 시간 ÷ 한 번에 처리하는 수 (+ AI 한도로 멈춘 시간)."""
    queue = p.jobs.pending()
    per = avg_job_seconds(p)
    conc = max(1, p.settings.load().concurrency)
    return {"seconds": round(queue * per / conc + (_ai_pause_left(p) if queue else 0)), "perItem": round(per, 1),
            "queue": queue}


class EstimateTranslation:
    """번역 전에 보여 줄 예상: 글자 수·조각 수·번역 시간·앞에 기다리는 작업과 그 시간. 번역 중이면 남은 시간."""

    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, item_id: str) -> dict:
        it = self.p.items.get(item_id)
        if not it:
            raise NotFound(item_id)
        parts = split_for_translation(it)
        total = translation_seconds(self.p, parts)
        busy = it.translation_status in ("queued", "running", "waiting")
        ahead = max(0, self.p.jobs.pending() - (1 if busy else 0))
        wait = ahead * avg_job_seconds(self.p) / max(1, self.p.settings.load().concurrency) + _ai_pause_left(self.p)
        done = it.translation_progress[0] if it.translation_progress and busy else 0
        left = translation_seconds(self.p, parts[done:]) if parts else 0
        lang = it.lang if it.lang is not None else lang_of(source_text(it))
        return {"lang": lang, "chars": sum(len(x) for x in parts), "chunks": len(parts), "seconds": round(total, 1),
                "queueAhead": 0 if it.translation_status == "running" else ahead,
                "waitSeconds": 0 if it.translation_status == "running" else round(wait, 1),
                "remainingSeconds": round(left + (0 if it.translation_status == "running" else wait), 1) if busy else None,
                "needsConfirm": sum(len(x) for x in parts) > CONFIRM_CHARS, "status": it.translation_status,
                "progress": it.translation_progress}


# ---------------- 번역 요청·취소 ----------------
class RequestTranslation:
    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, item_id: str) -> Item:
        it = self.p.items.get(item_id)
        if not it or it.deleted:
            raise NotFound(item_id)
        if it.status not in (Status.DONE, Status.WAITAI):
            raise Invalid("정리가 끝난 뒤에 번역할 수 있어요")
        if it.translation_status in ("queued", "running", "waiting"):
            return it
        if not split_for_translation(it):
            raise Invalid("번역할 글자가 없는 자료예요")
        it.translation_status = "queued"
        it.translation_error = ""
        it.translation_parts = []
        it.translation_progress = [0, len(split_for_translation(it))]
        self.p.items.save(it)
        self.p.jobs.push(it.id, STEP_TRANSLATE)
        self.p.changed(it.id)
        return it


class CancelTranslation:
    """번역 대기를 취소하거나, 다 된 번역본을 지운다(원문은 그대로)."""

    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, item_id: str) -> Item:
        it = self.p.items.get(item_id)
        if not it:
            raise NotFound(item_id)
        if it.translation_status == "running":
            raise Invalid("번역 중인 조각이 끝난 뒤에 취소할 수 있어요")
        had = bool(it.translation)
        it.translation_status, it.translation, it.translation_parts, it.translation_progress = "", "", [], []
        it.translation_error = ""
        self.p.items.save(it)
        if had:
            from .pipeline import reindex
            reindex(self.p, it)
        self.p.changed(it.id)
        return it


# ---------------- 번역본 내려받기 ----------------
LANG_NAMES = {"en": "영어", "ja": "일본어", "zh": "중국어", "other": "외국어"}
KST = timezone(timedelta(hours=9))


class DownloadTranslation:
    """번역본을 파일로 내려준다. 브라우저가 ‘다운로드’ 폴더에 저장한다. 이름은 ‘원래 이름_한국어 번역.pdf|txt’.
    - pdf: 글꼴을 넣은 PDF(PdfWriter 포트)
    - txt: 메모장에서도 한글이 깨지지 않게 UTF-8(BOM)"""

    FORMATS = ("txt", "pdf")

    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, item_id: str, fmt: str = "txt") -> Download:
        if fmt not in self.FORMATS:
            raise Invalid("PDF나 TXT로만 내려받을 수 있어요.")
        it = self.p.items.get(item_id)
        if not it or it.deleted:
            raise NotFound(item_id)
        if it.translation_status != "done" or not it.translation:
            raise Invalid("아직 번역본이 없어요. 먼저 한국어로 번역해 주세요.")
        stem = re.sub(r"\.[A-Za-z0-9]{1,6}$", "", P.download_name(it)) or "자료"
        when = (datetime.fromtimestamp(it.translated_at / 1000, tz=KST).strftime("%Y-%m-%d %H:%M")
                if it.translated_at else "")
        meta = [f"원문: {it.original_name or it.title} ({LANG_NAMES.get(it.lang or '', '외국어')})",
                "번역: Claude" + (f" {it.translation_model}" if it.translation_model else "") + (f" · {when}" if when else ""),
                "MARS에서 내려받은 한국어 번역본입니다. 원문은 MARS에 그대로 있어요."]
        name = f"{stem}_한국어 번역.{fmt}"
        if fmt == "pdf":
            return Download(name, self.p.pdf.document(it.title, meta, it.translation.strip()), "application/pdf")
        body = "\n".join([f"제목: {it.title}", *meta, "", ""]) + it.translation.strip() + "\n"
        return Download(name, "﻿".encode("utf-8") + body.encode("utf-8"), "text/plain; charset=utf-8")


# ---------------- worker의 번역 작업 ----------------
class TranslateJob:
    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, job: Job) -> None:
        p = self.p
        it = p.items.get(job.item_id)
        if not it or it.deleted or it.translation_status not in ("queued", "waiting", "running"):
            p.jobs.done(job)
            return
        if it.status not in (Status.DONE, Status.WAITAI):        # 정리 중이면 끝난 뒤에
            p.jobs.later(job, p.clock.now() + 5000, STEP_TRANSLATE)
            return
        parts = split_for_translation(it)
        done = list(it.translation_parts)
        if len(done) > len(parts):                               # 그사이 본문이 바뀌었으면 처음부터
            done = []
        s = p.settings.load()
        now = p.clock.now()
        if s.ai_paused_until and now < s.ai_paused_until:
            self._wait(it, job, s.ai_paused_until, len(done), len(parts))
            return
        it.translation_status = "running"
        it.translation_progress = [len(done), len(parts)]
        p.items.save(it)
        p.changed(it.id)
        lang = it.lang or lang_of(source_text(it))
        for i in range(len(done), len(parts)):
            started = time.monotonic()
            try:
                out = p.ai.translate(parts[i], lang, s.model_analyze)
            except AiLimitReached as e:
                resume = e.resume_at or p.clock.now() + LIMIT_WAIT_MS
                s.ai_paused_until, s.last_limit_at = resume, p.clock.now()
                p.settings.save(s)
                self._log(s.model_analyze, started, False, "limit")
                p.events.publish("ai.paused", {"until": resume})
                self._wait(it, job, resume, len(done), len(parts))
                return
            except AiUnavailable as e:
                self._log(s.model_analyze, started, False, str(e)[:60])
                self._wait(it, job, p.clock.now() + 60_000, len(done), len(parts))
                return
            except Exception as e:
                it.translation_status, it.translation_error = "failed", f"번역 중 오류가 났습니다: {type(e).__name__}"
                p.items.save(it)
                p.jobs.done(job)
                p.changed(it.id)
                return
            self._log(s.model_analyze, started, True, f"{len(parts[i])}자")
            done.append(out.strip())
            # 다른 곳에서 바뀐 값(제목·분류 등)을 덮지 않게 최신 상태를 다시 읽어 번역 칸만 고친다
            it = p.items.get(it.id) or it
            if it.translation_status == "":                       # 그사이 취소됨
                p.jobs.done(job)
                return
            it.translation_parts, it.translation_progress = done, [len(done), len(parts)]
            p.items.save(it)
            p.events.publish("translate.progress", {"id": it.id, "done": len(done), "total": len(parts)})
            p.changed(it.id)
        it.translation = "\n\n".join(done)
        it.translation_parts = []
        it.translation_status = "done"
        it.translation_model = s.model_analyze
        it.translated_at = p.clock.now()
        p.items.save(it)
        from .pipeline import reindex
        reindex(p, it)                                            # 번역본으로도 한국어 검색
        p.jobs.done(job)
        p.changed(it.id)

    def _wait(self, it: Item, job: Job, until: int, done: int, total: int) -> None:
        it.translation_status = "waiting"
        it.translation_progress = [done, total]
        self.p.items.save(it)
        self.p.jobs.later(job, until, STEP_TRANSLATE)
        self.p.changed(it.id)

    def _log(self, model: str, started: float, ok: bool, note: str) -> None:
        self.p.ai_log.add(AiCall(self.p.clock.now(), "translate", model, int((time.monotonic() - started) * 1000),
                                 ok, note))
