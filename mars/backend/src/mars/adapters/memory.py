"""메모리 어댑터: 테스트와 ‘DB 없이 돌려보기’에 쓴다. 실제 어댑터와 같은 계약 테스트를 통과해야 한다."""
from __future__ import annotations

import copy
import hashlib
import io
import math
import queue
import threading
import time
import uuid
import zipfile
from typing import Iterable, Iterator

from mars.application.ports import AiCall, Chunk, Hit, Job, SearchRecord, Settings
from mars.domain.model import Item


class SystemClock:
    def now(self) -> int:
        return int(time.time() * 1000)


class FixedClock:
    def __init__(self, now: int):
        self.t = now

    def now(self) -> int:
        return self.t

    def advance(self, ms: int) -> None:
        self.t += ms


class UuidIds:
    def new_id(self) -> str:
        return uuid.uuid4().hex[:16]


class SeqIds:
    def __init__(self) -> None:
        self.n = 0

    def new_id(self) -> str:
        self.n += 1
        return f"it{self.n}"


class MemoryItems:
    def __init__(self) -> None:
        self._d: dict[str, dict] = {}
        self._lock = threading.Lock()

    def add(self, item: Item) -> None:
        with self._lock:
            if item.id in self._d:
                raise KeyError(item.id)
            self._d[item.id] = item.to_dict()

    def save(self, item: Item) -> None:
        with self._lock:
            self._d[item.id] = item.to_dict()

    def get(self, item_id: str) -> Item | None:
        d = self._d.get(item_id)
        return Item.from_dict(copy.deepcopy(d)) if d else None

    def all(self, include_deleted: bool = False) -> list[Item]:
        out = [Item.from_dict(copy.deepcopy(d)) for d in list(self._d.values())]
        return out if include_deleted else [i for i in out if i.deleted_at is None]

    def by_sha(self, sha256: str) -> Item | None:
        for d in self._d.values():
            if d["sha256"] == sha256 and d["deleted_at"] is None:
                return Item.from_dict(copy.deepcopy(d))
        return None

    def by_original_name(self, name: str) -> list[Item]:
        n = name.lower()
        return [Item.from_dict(copy.deepcopy(d)) for d in self._d.values() if d["original_name"].lower() == n]

    def purge(self, item_id: str) -> None:
        with self._lock:
            self._d.pop(item_id, None)


class MemoryBlobs:
    def __init__(self) -> None:
        self._d: dict[str, bytes] = {}

    def put(self, data: bytes) -> str:
        sha = hashlib.sha256(data).hexdigest()
        self._d.setdefault(sha, data)
        return sha

    def get(self, sha256: str) -> bytes:
        return self._d[sha256]

    def exists(self, sha256: str) -> bool:
        return sha256 in self._d

    def delete(self, sha256: str) -> None:
        self._d.pop(sha256, None)


class MemoryIndex:
    def __init__(self) -> None:
        self._c: dict[str, list[Chunk]] = {}

    def replace(self, item_id: str, chunks: list[Chunk]) -> None:
        self._c[item_id] = list(chunks)

    def remove(self, item_id: str) -> None:
        self._c.pop(item_id, None)

    def keyword(self, terms: list[str], limit: int = 50) -> list[Hit]:
        terms_l = [t.lower() for t in terms if t]
        hits = []
        for item_id, chunks in self._c.items():
            for c in chunks:
                toks = {t.lower() for t in c.tokens}
                low = c.text.lower()
                # 형태소가 맞으면 1점, 부분 일치(pg_trgm 대신)면 0.5점. 0번 조각(제목·태그)은 가중치
                s = sum(1.0 if t in toks else (0.5 if t in low else 0) for t in terms_l)
                if s:
                    hits.append(Hit(item_id, s * (1.5 if c.ord == 0 else 1.0), c.ord))
        return sorted(hits, key=lambda h: -h.score)[:limit]

    def semantic(self, vector: list[float], limit: int = 50) -> list[Hit]:
        hits = []
        for item_id, chunks in self._c.items():
            for c in chunks:
                if c.vector:
                    hits.append(Hit(item_id, _cos(vector, c.vector), c.ord))
        return sorted(hits, key=lambda h: -h.score)[:limit]

    def chunks(self, item_id: str) -> list[Chunk]:
        return list(self._c.get(item_id, []))

    def item_vector(self, item_id: str) -> list[float] | None:
        head = [c.vector for c in self._c.get(item_id, []) if c.ord == 0 and c.vector]
        if head:                       # 자료를 대표하는 벡터: 제목·태그·요약 조각
            return list(head[0])
        vs = [c.vector for c in self._c.get(item_id, []) if c.vector]
        if not vs:
            return None
        return [sum(x) / len(vs) for x in zip(*vs)]

    def item_tokens(self, item_id: str) -> list[str]:
        return [t for c in self._c.get(item_id, []) for t in c.tokens]


def _cos(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class MemoryJobs:
    def __init__(self) -> None:
        self._jobs: list[dict] = []
        self._n = 0
        self._lock = threading.Lock()

    def push(self, item_id: str, from_step: int, run_after: int = 0) -> None:
        with self._lock:
            # 같은 자료의 대기 작업은 하나만(가장 앞 단계부터)
            for j in self._jobs:
                if j["item_id"] == item_id and not j["locked"]:
                    j["from_step"] = min(j["from_step"], from_step)
                    j["run_after"] = min(j["run_after"], run_after)
                    return
            self._n += 1
            self._jobs.append({"id": self._n, "item_id": item_id, "from_step": from_step, "run_after": run_after,
                               "attempts": 0, "locked": False})

    def take(self, now: int) -> Job | None:
        with self._lock:
            for j in self._jobs:
                if not j["locked"] and j["run_after"] <= now:
                    j["locked"] = True
                    j["attempts"] += 1
                    return Job(j["id"], j["item_id"], j["from_step"], j["attempts"])
        return None

    def done(self, job: Job) -> None:
        with self._lock:
            self._jobs = [j for j in self._jobs if j["id"] != job.id]

    def later(self, job: Job, run_after: int, from_step: int | None = None) -> None:
        with self._lock:
            for j in self._jobs:
                if j["id"] == job.id:
                    j["locked"], j["run_after"] = False, run_after
                    if from_step is not None:
                        j["from_step"] = from_step

    def pending(self) -> int:
        return len(self._jobs)

    def cancel(self, item_id: str) -> None:
        with self._lock:
            self._jobs = [j for j in self._jobs if j["item_id"] != item_id or j["locked"]]


class MemoryEvents:
    """같은 프로세스 안의 구독자에게 나눠 준다(SSE)."""

    def __init__(self) -> None:
        self._subs: list[queue.Queue] = []
        self._lock = threading.Lock()
        self.log: list[tuple[str, dict]] = []

    def publish(self, kind: str, data: dict) -> None:
        self.log.append((kind, data))
        if len(self.log) > 500:
            del self.log[:250]
        with self._lock:
            for q in self._subs:
                q.put({"kind": kind, **data})

    def subscribe(self) -> Iterator[dict]:
        q: queue.Queue = queue.Queue()
        with self._lock:
            self._subs.append(q)
        try:
            while True:
                try:
                    yield q.get(timeout=15)
                except queue.Empty:
                    yield {"kind": "ping"}
        finally:
            with self._lock:
                self._subs.remove(q)


class MemorySettings:
    def __init__(self, s: Settings | None = None) -> None:
        self._s = s or Settings()

    def load(self) -> Settings:
        return copy.deepcopy(self._s)

    def save(self, s: Settings) -> None:
        self._s = copy.deepcopy(s)


class MemoryFeedback:
    def __init__(self) -> None:
        self._d: dict[str, set[str]] = {}

    def dismiss(self, key: str, item_id: str) -> None:
        self._d.setdefault(key, set()).add(item_id)

    def undismiss(self, key: str, item_id: str) -> None:
        self._d.get(key, set()).discard(item_id)

    def dismissed(self, key: str) -> set[str]:
        return set(self._d.get(key, set()))


class MemoryHistory:
    def __init__(self) -> None:
        self._d: dict[str, SearchRecord] = {}

    def find(self, query: str, filters: dict) -> SearchRecord | None:
        for r in self._d.values():
            if r.query == query and r.filters == filters:
                return copy.deepcopy(r)
        return None

    def get(self, record_id: str) -> SearchRecord | None:
        r = self._d.get(record_id)
        return copy.deepcopy(r) if r else None

    def upsert(self, rec: SearchRecord) -> None:
        self._d[rec.id] = copy.deepcopy(rec)

    def recent(self, limit: int) -> list[SearchRecord]:
        return [copy.deepcopy(r) for r in sorted(self._d.values(), key=lambda r: -r.at)[:limit]]

    def trim(self, keep: int) -> None:
        for r in sorted(self._d.values(), key=lambda r: -r.at)[keep:]:
            self._d.pop(r.id, None)

    def delete(self, record_id: str) -> None:
        self._d.pop(record_id, None)

    def clear(self) -> None:
        self._d.clear()


class MemoryAiLog:
    def __init__(self) -> None:
        self._c: list[AiCall] = []

    def add(self, call: AiCall) -> None:
        self._c.append(call)
        if len(self._c) > 2000:
            del self._c[:1000]

    def since(self, at: int) -> list[AiCall]:
        return [c for c in self._c if c.at >= at]


class ZipArchive:
    def zip(self, files: Iterable[tuple[str, bytes]]) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in files:
                z.writestr(name, data)
        return buf.getvalue()


class RecordingPdf:
    """테스트용 PDF: 받은 내용을 기록하고 PDF 머리말이 붙은 바이트를 돌려준다(실제 그리기는 adapters.pdf)."""

    def __init__(self) -> None:
        self.made: list[dict] = []

    def document(self, title: str, meta: list[str], markdown: str) -> bytes:
        self.made.append({"title": title, "meta": list(meta), "markdown": markdown})
        return ("%PDF-1.4\n% test\n" + "\n".join([title, *meta, markdown])).encode("utf-8")
