"""자료 목록·상세·정보 고치기·휴지통·여러 자료 처리·원본 내려받기·진행 상황·설정."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from mars.domain.model import DOC_TYPES, DOMAINS, RUNNING, Item, Status
from mars.domain import policies as P

from .context import Ports
from .ingest import Invalid, NotFound
from .ports import Settings

TRASH_DAYS = 30
DAY = 86_400_000


class ListItems:
    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, include_superseded: bool = False) -> list[Item]:
        out = [i for i in self.p.items.all() if not i.deleted and (include_superseded or i.superseded_by is None)]
        return sorted(out, key=lambda i: -i.saved_at)


class GetItem:
    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, item_id: str) -> Item:
        it = self.p.items.get(item_id)
        if not it:
            raise NotFound(item_id)
        return it


EDITABLE = {"title": "제목", "domain": "카테고리", "doc_type": "문서 종류", "tags": "태그", "doc_date": "문서 날짜",
            "summary_short": "요약", "ai_excluded": "AI 분석"}


class UpdateItemInfo:
    """자료 정보 고치기. 고친 값은 다시 분석해도 덮어쓰지 않는다(D-13)."""

    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, item_id: str, changes: dict) -> Item:
        it = GetItem(self.p).execute(item_id)
        now = self.p.clock.now()
        for name, value in changes.items():
            if name not in EDITABLE:
                raise Invalid(f"고칠 수 없는 항목: {name}")
            if name == "domain" and value not in DOMAINS:
                raise Invalid("알 수 없는 카테고리")
            if name == "doc_type" and value not in DOC_TYPES:
                raise Invalid("알 수 없는 문서 종류")
            if name == "title":
                value = str(value).strip()[:P.MAX_TITLE]
                if not value:
                    raise Invalid("제목을 비울 수 없어요")
            if name == "tags":
                value = [str(t).strip()[:20] for t in value if str(t).strip()][:8]
            if name == "summary_short":
                value = str(value).strip()[:300]
            if name == "ai_excluded":
                value = bool(value)
            old = getattr(it, name)
            if old == value:
                continue
            show = {"domain": lambda v: DOMAINS.get(v, v), "ai_excluded": lambda v: "제외" if v else "포함"}.get(
                name, lambda v: ", ".join(v) if isinstance(v, list) else v)
            it.record(now, EDITABLE[name], show(old), show(value))
            setattr(it, name, value)
            if name == "summary_short":
                it.summary_long = value
                it.override("summary_long")
            if name != "ai_excluded":
                it.override(name)
            if name in ("domain", "doc_type"):
                it.confidence = 1.0
        self.p.items.save(it)
        self.p.changed(it.id)
        return it


class BulkCategory:
    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, ids: list[str], domain: str) -> int:
        n = 0
        for i in ids:
            it = self.p.items.get(i)
            if it and not it.deleted and it.domain != domain:
                UpdateItemInfo(self.p).execute(i, {"domain": domain})
                n += 1
        return n


class TrashItems:
    """삭제는 30일 휴지통, 한 번에 되돌리기."""

    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, ids: list[str]) -> int:
        now, n = self.p.clock.now(), 0
        for i in ids:
            it = self.p.items.get(i)
            if it and not it.deleted:
                it.deleted_at = now
                self.p.items.save(it)
                self.p.jobs.cancel(i)
                n += 1
        self.p.changed()
        return n


class RestoreItems:
    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, ids: list[str]) -> int:
        n = 0
        for i in ids:
            it = self.p.items.get(i)
            if it and it.deleted:
                it.deleted_at = None
                if it.status in RUNNING or it.status == Status.WAITAI:
                    it.status = Status.QUEUED
                    self.p.jobs.push(it.id, 0)
                self.p.items.save(it)
                n += 1
        self.p.changed()
        return n


class PurgeTrash:
    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self) -> int:
        limit = self.p.clock.now() - TRASH_DAYS * DAY
        n = 0
        for it in self.p.items.all(include_deleted=True):
            if it.deleted_at and it.deleted_at < limit:
                self.p.index.remove(it.id)
                self.p.items.purge(it.id)
                if it.sha256 and not self.p.items.by_sha(it.sha256):
                    self.p.blobs.delete(it.sha256)
                n += 1
        return n


@dataclass
class Download:
    filename: str
    data: bytes
    media_type: str


class DownloadOriginals:
    """원본 내려받기: 하나면 그대로, 여럿이면 ZIP. 이름이 겹치면 (2)."""

    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, ids: list[str]) -> Download:
        items = [self.p.items.get(i) for i in ids]
        items = [i for i in items if i and not i.deleted]
        if not items:
            raise Invalid("내려받을 자료를 먼저 골라 주세요.")
        names = P.unique_names([P.download_name(i) for i in items])
        files = [(n, self._bytes(i)) for n, i in zip(names, items)]
        if len(files) == 1:
            return Download(files[0][0], files[0][1], "application/octet-stream")
        stamp = datetime.fromtimestamp(self.p.clock.now() / 1000, tz=timezone.utc).strftime("%Y%m%d")
        return Download(f"MARS_원본_{len(files)}개_{stamp}.zip", self.p.archive.zip(files), "application/zip")

    def _bytes(self, it: Item) -> bytes:
        if it.fmt in ("url", "yt"):
            body = "\n".join(f"<p>{p}</p>" for page in it.pages for p in page)
            return (f'<!doctype html><meta charset="utf-8"><title>{it.title}</title>'
                    f'<p><a href="{it.original_name}">{it.original_name}</a></p>{body}').encode()
        if it.is_text and it.text:
            return it.text.encode("utf-8")
        return self.p.blobs.get(it.sha256)


class Overview:
    """정리 단계 막대와 진행 상황 화면의 숫자."""

    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self) -> dict:
        now = self.p.clock.now()
        items = [i for i in self.p.items.all() if not i.deleted and i.superseded_by is None]
        count = {s.value: 0 for s in Status}
        for i in items:
            count[i.status.value] += 1
        s = self.p.settings.load()
        calls = self.p.ai_log.since(now - 5 * 3600_000)
        paused = bool(s.ai_paused_until and now < s.ai_paused_until)
        from .translate import processing_eta
        return {
            "eta": processing_eta(self.p),
            "counts": count,
            "doneToday": sum(1 for i in items if i.status == Status.DONE and i.saved_at >= now - DAY),
            "needsCheck": sum(1 for i in items if i.needs_check or i.status == Status.HELD or i.same_name_of),
            "queue": self.p.jobs.pending(),
            "ai": {"name": self.p.ai.name, "paused": paused, "pausedUntil": s.ai_paused_until if paused else None,
                   "lastLimitAt": s.last_limit_at, "calls5h": len(calls),
                   "failed5h": sum(1 for c in calls if not c.ok),
                   "recent": [{"at": c.at, "task": c.task, "model": c.model, "ms": c.ms, "ok": c.ok, "note": c.note}
                              for c in sorted(calls, key=lambda c: -c.at)[:20]]},
            "settings": settings_dict(s),
        }


def settings_dict(s: Settings) -> dict:
    return {"modelAnalyze": s.model_analyze, "modelAnswer": s.model_answer, "concurrency": s.concurrency,
            "maxFileMb": s.max_file_mb, "saveSearchHistory": s.save_search_history}


MODELS = ("claude-sonnet-5-5", "claude-opus-5-5")


class SaveSettings:
    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, d: dict) -> Settings:
        s = self.p.settings.load()
        if "modelAnalyze" in d:
            if d["modelAnalyze"] not in MODELS:
                raise Invalid("알 수 없는 모델")
            s.model_analyze = d["modelAnalyze"]
        if "modelAnswer" in d:
            if d["modelAnswer"] not in MODELS:
                raise Invalid("알 수 없는 모델")
            s.model_answer = d["modelAnswer"]
        if "concurrency" in d:
            s.concurrency = max(1, min(4, int(d["concurrency"])))
        if "maxFileMb" in d:
            s.max_file_mb = max(1, min(2000, int(d["maxFileMb"])))
        if "saveSearchHistory" in d:
            s.save_search_history = bool(d["saveSearchHistory"])
        self.p.settings.save(s)
        self.p.events.publish("settings.changed", settings_dict(s))
        return s
