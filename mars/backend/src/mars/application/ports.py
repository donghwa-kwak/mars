"""포트(Protocol): 유스케이스가 바깥 세계를 만나는 유일한 문. 구현은 adapters에, 주입은 bootstrap에서."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Iterator, Protocol

from mars.domain.model import Analysis, Item


# ---------- 값 ----------
@dataclass
class Representation:
    """변환기가 만든 표준 문서."""
    pages: list[list[str]]
    images: list[bytes] = field(default_factory=list)   # AI가 직접 봐야 하는 이미지(사진·스캔본)
    title_hint: str = ""


class ConversionError(Exception):
    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind  # encrypted · corrupt · unsupported · temporary


class AiLimitReached(Exception):
    """구독 사용량 한도. resume_at(epoch ms)이 오면 그때 다시."""
    def __init__(self, resume_at: int | None, message: str = "AI 사용량 한도에 걸렸습니다"):
        super().__init__(message)
        self.resume_at = resume_at


class AiUnavailable(Exception):
    pass


@dataclass
class Chunk:
    item_id: str
    ord: int
    text: str
    tokens: list[str]
    vector: list[float] | None = None


@dataclass
class Hit:
    item_id: str
    score: float
    chunk_ord: int = 0


@dataclass
class Job:
    id: int
    item_id: str
    from_step: int
    attempts: int = 0


@dataclass
class Settings:
    model_analyze: str = "claude-sonnet-5-5"
    model_answer: str = "claude-sonnet-5-5"
    concurrency: int = 1
    max_file_mb: int = 500
    ai_paused_until: int | None = None   # 한도에 걸려 AI 분석을 멈춘 시각까지
    last_limit_at: int | None = None
    save_search_history: bool = True     # 최근 검색 기록 저장(설정에서 끌 수 있음)


@dataclass
class SearchRecord:
    """최근 검색 한 건: 검색어·필터·검색 시각·결과 수·그 검색에서 열어 본 자료(최근 순)."""
    id: str
    query: str
    filters: dict
    at: int
    count: int
    opened: list[str] = field(default_factory=list)


@dataclass
class AiCall:
    at: int
    task: str
    model: str
    ms: int
    ok: bool
    note: str = ""


# ---------- 포트 ----------
class Clock(Protocol):
    def now(self) -> int: ...          # epoch ms


class IdGenerator(Protocol):
    def new_id(self) -> str: ...


class ItemRepository(Protocol):
    def add(self, item: Item) -> None: ...
    def save(self, item: Item) -> None: ...
    def get(self, item_id: str) -> Item | None: ...
    def all(self, include_deleted: bool = False) -> list[Item]: ...
    def by_sha(self, sha256: str) -> Item | None: ...
    def by_original_name(self, name: str) -> list[Item]: ...
    def purge(self, item_id: str) -> None: ...


class BlobStore(Protocol):
    def put(self, data: bytes) -> str: ...            # sha256 반환. 같은 내용은 한 번만 저장
    def get(self, sha256: str) -> bytes: ...
    def exists(self, sha256: str) -> bool: ...
    def delete(self, sha256: str) -> None: ...


class DocumentConverter(Protocol):
    def convert(self, data: bytes, fmt: str, name: str) -> Representation: ...


class AiAssistant(Protocol):
    name: str
    def analyze(self, title: str, text: str, images: list[bytes], model: str) -> Analysis: ...
    def answer(self, question: str, sources: list[tuple[str, str]], model: str) -> str: ...
    def translate(self, text: str, source_lang: str, model: str) -> str: ...
    def probe(self) -> bool: ...


class Embedder(Protocol):
    dim: int
    def embed(self, texts: list[str]) -> list[list[float]]: ...


class Tokenizer(Protocol):
    def nouns(self, text: str) -> list[str]: ...


class SearchIndex(Protocol):
    def replace(self, item_id: str, chunks: list[Chunk]) -> None: ...
    def remove(self, item_id: str) -> None: ...
    def keyword(self, terms: list[str], limit: int = 50) -> list[Hit]: ...
    def semantic(self, vector: list[float], limit: int = 50) -> list[Hit]: ...
    def chunks(self, item_id: str) -> list[Chunk]: ...
    def item_vector(self, item_id: str) -> list[float] | None: ...
    def item_tokens(self, item_id: str) -> list[str]: ...


class JobQueue(Protocol):
    def push(self, item_id: str, from_step: int, run_after: int = 0) -> None: ...
    def take(self, now: int) -> Job | None: ...
    def done(self, job: Job) -> None: ...
    def later(self, job: Job, run_after: int, from_step: int | None = None) -> None: ...
    def pending(self) -> int: ...
    def cancel(self, item_id: str) -> None: ...


class Events(Protocol):
    def publish(self, kind: str, data: dict) -> None: ...
    def subscribe(self) -> Iterator[dict]: ...


class SettingsRepository(Protocol):
    def load(self) -> Settings: ...
    def save(self, s: Settings) -> None: ...


class FeedbackRepository(Protocol):
    """‘관련 없음’으로 숨긴 연관 자료."""
    def dismiss(self, key: str, item_id: str) -> None: ...
    def undismiss(self, key: str, item_id: str) -> None: ...
    def dismissed(self, key: str) -> set[str]: ...


class SearchHistory(Protocol):
    """최근 검색 기록."""
    def find(self, query: str, filters: dict) -> SearchRecord | None: ...
    def get(self, record_id: str) -> SearchRecord | None: ...
    def upsert(self, rec: SearchRecord) -> None: ...
    def recent(self, limit: int) -> list[SearchRecord]: ...
    def trim(self, keep: int) -> None: ...
    def delete(self, record_id: str) -> None: ...
    def clear(self) -> None: ...


class AiCallLog(Protocol):
    def add(self, call: AiCall) -> None: ...
    def since(self, at: int) -> list[AiCall]: ...


class ArchiveWriter(Protocol):
    def zip(self, files: Iterable[tuple[str, bytes]]) -> bytes: ...


class PdfWriter(Protocol):
    """제목·정보 줄·마크다운 본문으로 PDF 파일을 만든다(번역본 내려받기)."""
    def document(self, title: str, meta: list[str], markdown: str) -> bytes: ...
