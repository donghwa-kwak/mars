"""자료 넣기: 올리기, 붙여넣기, 메모, 같은 이름 확인, 파일 바꾸기, 민감한 이름 확인."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from mars.domain.model import STEP_CONVERT, STEP_INDEX, Item, Status, Version
from mars.domain import policies as P

from .context import Ports


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


class Invalid(Exception):
    pass


@dataclass
class UploadedFile:
    name: str
    data: bytes
    mime: str = ""
    rel_path: str = ""     # 폴더 올리기의 상대 경로


@dataclass
class UploadResult:
    created: list[str] = field(default_factory=list)
    duplicates: list[dict] = field(default_factory=list)   # {name, existingId}
    rejected: list[dict] = field(default_factory=list)     # {name, reason}
    same_name: list[dict] = field(default_factory=list)    # {name, newId, existingId}


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp949", "utf-16"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


class _Base:
    def __init__(self, ports: Ports):
        self.p = ports

    def _get(self, item_id: str) -> Item:
        it = self.p.items.get(item_id)
        if not it:
            raise NotFound(item_id)
        return it

    def _enqueue(self, it: Item, step: int) -> None:
        self.p.jobs.push(it.id, step)


class UploadFiles(_Base):
    """드롭·여러 파일 고르기·폴더 통째로(FR-ING-01~04, 12)."""

    def execute(self, files: list[UploadedFile], source: str = "upload") -> UploadResult:
        res = UploadResult()
        limit = self.p.settings.load().max_file_mb * 1024 * 1024
        for f in files:
            path = f.rel_path or f.name
            if P.is_hidden_path(path):
                continue
            if len(f.data) > limit:
                res.rejected.append({"name": f.name, "reason": f"{limit // 1048576}MB가 넘어 올릴 수 없습니다"})
                continue
            sha = hashlib.sha256(f.data).hexdigest()
            dup = self.p.items.by_sha(sha)
            if dup and not dup.deleted:
                res.duplicates.append({"name": f.name, "existingId": dup.id})
                continue
            it = self._new_item(f, sha, source)
            same = [e for e in self.p.items.by_original_name(f.name) if P.is_same_name_candidate(f.name, sha, e)]
            self.p.blobs.put(f.data)
            if same:
                existing = max(same, key=lambda e: e.saved_at)
                it.same_name_of = existing.id
                self.p.items.add(it)
                res.same_name.append({"name": f.name, "newId": it.id, "existingId": existing.id})
            else:
                self.p.items.add(it)
                self._route(it)
            res.created.append(it.id)
        if res.created:
            self.p.changed()
        return res

    def _new_item(self, f: UploadedFile, sha: str, source: str) -> Item:
        fmt = P.fmt_of(f.name, f.mime)
        it = Item(id=self.p.ids.new_id(), title=P.title_of_filename(f.name), fmt=fmt, saved_at=self.p.clock.now(),
                  source="folder" if f.rel_path and "/" in f.rel_path.replace("\\", "/") else source,
                  original_name=f.name.replace("\\", "/").rsplit("/", 1)[-1], sha256=sha, size=len(f.data))
        if fmt in ("md", "txt"):
            it.text = _decode(f.data)
            it.pages = P.pages_from_text(it.text)
        return it

    def _route(self, it: Item) -> None:
        if P.is_sensitive_name(it.original_name or it.title):
            it.status = Status.HELD
            self.p.items.save(it)
        else:
            self._enqueue(it, STEP_CONVERT)


class ResolveSameName(_Base):
    """같은 이름 확인 창의 선택: version(새 버전으로 묶기) · separate(별개 자료) · cancel(취소)."""

    def execute(self, item_id: str, choice: str) -> Item | None:
        it = self._get(item_id)
        if not it.same_name_of:
            raise Invalid("같은 이름 확인을 기다리는 자료가 아닙니다")
        old = self.p.items.get(it.same_name_of)
        it.same_name_of = None
        if choice == "cancel":
            self.p.items.purge(it.id)
            if not self.p.items.by_sha(it.sha256):
                self.p.blobs.delete(it.sha256)
            self.p.changed()
            return None
        if choice == "version" and old:
            group = old.version_group_id or old.id
            old.version_group_id = group
            old.superseded_by = it.id
            it.version_group_id = group
            # 사용자가 고친 분류·제목은 새 버전에도 이어 준다
            for name in old.overrides:
                if name in ("title", "domain", "doc_type", "tags", "doc_date"):
                    setattr(it, name, getattr(old, name))
                    it.override(name)
            self.p.items.save(old)
            self.p.index.remove(old.id)
        elif choice == "separate":
            taken = {x.title for x in self.p.items.all() if x.id != it.id}
            if it.title in taken:
                it.title = P.separate_title(it.title, taken)
        elif choice != "version":
            raise Invalid(f"알 수 없는 선택: {choice}")
        self.p.items.save(it)
        UploadFiles(self.p)._route(it)
        self.p.changed(it.id)
        return it


class PasteContent(_Base):
    """Ctrl+V: 글은 메모, 링크는 웹페이지·유튜브 자료(FR-ING-02)."""

    def execute(self, text: str) -> Item:
        text = (text or "").strip()
        if not text:
            raise Invalid("붙여넣은 내용이 비어 있어요")
        now = self.p.clock.now()
        if text.startswith(("http://", "https://")) and " " not in text and "\n" not in text:
            yt = "youtu" in text
            short = text.split("://", 1)[1]
            title = ("유튜브 영상 " + short[:28]) if yt else short[:48]
            data = text.encode()
            it = Item(id=self.p.ids.new_id(), title=title, fmt="yt" if yt else "url", saved_at=now, source="paste",
                      original_name=text, sha256=hashlib.sha256(data).hexdigest(), size=0)
            self.p.blobs.put(data)
        else:
            it = _note_item(self.p, P.title_from_text(text, "붙여넣은 메모"), text, "paste", False)
        self.p.items.add(it)
        self._enqueue(it, STEP_CONVERT)
        self.p.changed(it.id)
        return it


def _note_item(p: Ports, title: str, text: str, source: str, ai_excluded: bool) -> Item:
    data = text.encode("utf-8")
    sha = hashlib.sha256(data).hexdigest()
    p.blobs.put(data)
    return Item(id=p.ids.new_id(), title=title[:P.MAX_TITLE], fmt="note", saved_at=p.clock.now(), source=source,
                original_name=f"{title[:P.MAX_TITLE]}.md", sha256=sha, size=len(data), text=text,
                pages=P.pages_from_text(text), ai_excluded=ai_excluded)


class SaveNote(_Base):
    """새 메모 쓰기(FR-ING-11)."""

    def execute(self, title: str, text: str, ai_excluded: bool = False) -> Item:
        text = (text or "").rstrip()
        title = (title or "").strip()
        if not text.strip() and not title:
            raise Invalid("빈 메모는 저장하지 않았어요. 내용을 적어주세요.")
        it = _note_item(self.p, title or P.title_from_text(text), text, "write", ai_excluded)
        if title:
            it.override("title")
        self.p.items.add(it)
        self._enqueue(it, STEP_CONVERT)
        self.p.changed(it.id)
        return it


class EditText(_Base):
    """메모·MD·TXT 편집: 이전 본문은 버전으로, ‘검색 준비’부터 다시(FR-VIEW-09). base는 화면이 연 버전 수."""

    def execute(self, item_id: str, title: str | None, text: str, base: int) -> Item:
        it = self._get(item_id)
        if not it.is_text:
            raise Invalid("메모·MD·TXT만 화면에서 고칠 수 있어요")
        if base != len(it.versions):
            raise Conflict("다른 창에서 먼저 고쳤어요. 최신 내용을 다시 불러와 주세요.")
        now = self.p.clock.now()
        text = (text or "").rstrip()
        changed_text = text != it.text
        if changed_text:
            it.record(now, "본문", f"{len(it.text)}자", f"{len(text)}자")
            it.versions.append(Version(now, it.text))
            it.text = text
            it.pages = P.pages_from_text(text)
            it.size = len(text.encode("utf-8"))
        t = (title or "").strip()
        if t and t != it.title:
            it.record(now, "제목", it.title, t)
            it.title = t[:P.MAX_TITLE]
            it.override("title")
        if changed_text and it.status in (Status.DONE, Status.WAITAI, Status.FAILED):
            it.status = Status.QUEUED
            self.p.items.save(it)
            self._enqueue(it, STEP_INDEX)
        else:
            self.p.items.save(it)
        self.p.changed(it.id)
        return it


class ReplaceFile(_Base):
    """실패한 자료의 원본을 다른 파일로 바꾸고 처음부터(FR-FLOW)."""

    def execute(self, item_id: str, f: UploadedFile) -> Item:
        it = self._get(item_id)
        if it.status in (Status.CONVERTING, Status.INDEXING, Status.ANALYZING):
            raise Conflict("정리 중인 자료는 바꿀 수 없어요")
        sha = hashlib.sha256(f.data).hexdigest()
        self.p.blobs.put(f.data)
        now = self.p.clock.now()
        it.record(now, "원본 파일", it.original_name, f.name)
        it.original_name, it.sha256, it.size = f.name, sha, len(f.data)
        it.fmt = P.fmt_of(f.name, f.mime)
        if "title" not in it.overrides:
            it.title = P.title_of_filename(f.name)
        if it.fmt in ("md", "txt"):
            it.text = _decode(f.data)
            it.pages = P.pages_from_text(it.text)
        it.requeue(retrying=True)
        self.p.items.save(it)
        self._enqueue(it, STEP_CONVERT)
        self.p.changed(it.id)
        return it


class DecideSensitive(_Base):
    """민감한 이름 확인: exclude=True면 AI 분석 제외(내 PC 안에서만 글자 읽기)."""

    def execute(self, item_id: str, exclude: bool) -> Item:
        it = self._get(item_id)
        if it.status != Status.HELD:
            raise Invalid("확인을 기다리는 자료가 아닙니다")
        it.ai_excluded = exclude
        it.requeue()
        self.p.items.save(it)
        self._enqueue(it, STEP_CONVERT)
        self.p.changed(it.id)
        return it
