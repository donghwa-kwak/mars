"""도메인 모델: 자료(Item)와 상태 변화. 표준 라이브러리만 쓴다."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any


class Status(str, Enum):
    QUEUED = "queued"          # 대기
    CONVERTING = "converting"  # 파일 읽기
    INDEXING = "indexing"      # 검색 준비
    ANALYZING = "analyzing"    # AI 분석
    WAITAI = "waitai"          # AI 한도로 대기(검색은 가능)
    HELD = "held"              # 민감한 이름 → 사용자 확인 필요
    FAILED = "failed"
    DONE = "done"


RUNNING = (Status.QUEUED, Status.CONVERTING, Status.INDEXING, Status.ANALYZING)

# 단계 번호: 0=파일 읽기부터, 1=검색 준비부터, 2=AI 분석부터
STEP_CONVERT, STEP_INDEX, STEP_ANALYZE = 0, 1, 2
STEP_TRANSLATE = 9   # 번역 작업(정리 흐름과 따로, 원할 때만)
STEP_REINDEX = 8     # 검색 색인만 다시 만들기(임베딩 모델이 바뀌었을 때, AI 재분석 없음)

DOMAINS: dict[str, str] = {"life": "생활", "work": "회사", "school": "학교", "etc": "스크랩"}

DOC_TYPES: list[str] = [
    "계약서", "영수증·청구서", "증명서·증권", "건강·의료", "여행·예약", "금융·세금", "회의록", "보고서",
    "기획·제안서", "공문·품의", "매뉴얼·가이드", "데이터·표", "발표자료", "강의자료", "과제", "시험",
    "학사·행정", "논문·참고문헌", "기사", "영상", "SNS 캡처", "사진 기록", "아이디어·메모", "서식·양식", "기타",
]

FMT_LABEL: dict[str, str] = {
    "pdf": "PDF", "docx": "Word", "xlsx": "Excel", "csv": "CSV", "pptx": "PPT", "hwp": "한글", "jpg": "이미지",
    "url": "웹페이지", "yt": "유튜브", "note": "메모", "md": "Markdown", "txt": "TXT", "zip": "ZIP",
    "audio": "음성", "file": "파일",
}
TEXT_FORMATS = frozenset({"note", "md", "txt"})


class InvalidTransition(Exception):
    pass


@dataclass
class HistoryEntry:
    at: int          # epoch ms
    field: str       # 사람이 읽는 이름(예: 카테고리)
    before: str
    after: str


@dataclass
class Version:
    at: int
    text: str


@dataclass
class Item:
    id: str
    title: str
    fmt: str
    saved_at: int                      # epoch ms
    source: str = "upload"             # upload · paste · write · folder
    original_name: str = ""
    sha256: str = ""
    size: int = 0
    domain: str = "etc"
    doc_type: str = "기타"
    doc_date: int | None = None
    tags: list[str] = field(default_factory=list)
    summary_short: str = ""
    summary_long: str = ""
    key_points: list[str] = field(default_factory=list)
    confidence: float = 0.0
    status: Status = Status.QUEUED
    fail_stage: str | None = None
    fail_kind: str | None = None       # encrypted · corrupt · unsupported · temporary
    error: str = ""
    attempts: int = 0
    retrying: bool = False
    recovered: bool = False
    ai_excluded: bool = False
    overrides: list[str] = field(default_factory=list)  # 사용자가 직접 고친 필드
    history: list[HistoryEntry] = field(default_factory=list)
    versions: list[Version] = field(default_factory=list)
    text: str = ""                     # 메모·MD·TXT 본문(편집 가능)
    pages: list[list[str]] = field(default_factory=list)   # 표준 문서(쪽 → 문단)
    version_group_id: str | None = None
    same_name_of: str | None = None    # 같은 이름 확인을 기다리는 중이면 기존 자료 id
    superseded_by: str | None = None   # 새 버전으로 묶여 목록에서 숨는 이전본
    deleted_at: int | None = None
    model: str = ""                    # 분석한 AI 모델
    lang: str | None = None            # 본문 언어(ko·en·ja·zh·other, ""=글자 없음, None=아직 모름)
    translation: str = ""              # 한국어 번역본(원문은 그대로 둔다)
    translation_status: str = ""       # "" · queued · running · waiting(AI 한도) · done · failed
    translation_progress: list[int] = field(default_factory=list)   # [끝난 조각, 전체 조각]
    translation_parts: list[str] = field(default_factory=list)      # 이어서 번역하기 위한 끝난 조각들
    translation_error: str = ""
    translation_model: str = ""
    translated_at: int | None = None

    # ---- 읽기 ----
    @property
    def is_text(self) -> bool:
        return self.fmt in TEXT_FORMATS

    @property
    def deleted(self) -> bool:
        return self.deleted_at is not None

    @property
    def searchable(self) -> bool:
        """검색 목록에 나오는가: 완료 또는 AI 대기(검색 준비는 끝남)이고, 삭제·이전본이 아님."""
        return (self.status in (Status.DONE, Status.WAITAI) and not self.deleted
                and self.superseded_by is None and self.same_name_of is None)

    @property
    def needs_check(self) -> bool:
        return self.status == Status.DONE and not self.ai_excluded and self.confidence < 0.6

    # ---- 상태 변화(5장 상태도) ----
    def start(self, step: int) -> None:
        target = {STEP_CONVERT: Status.CONVERTING, STEP_INDEX: Status.INDEXING, STEP_ANALYZE: Status.ANALYZING}[step]
        allowed = {
            Status.CONVERTING: {Status.QUEUED, Status.FAILED},
            Status.INDEXING: {Status.CONVERTING, Status.QUEUED, Status.DONE, Status.FAILED},
            Status.ANALYZING: {Status.INDEXING, Status.WAITAI, Status.QUEUED, Status.DONE, Status.FAILED},
        }[target]
        if self.status not in allowed:
            raise InvalidTransition(f"{self.status.value} → {target.value}")
        if step == STEP_CONVERT:
            self.attempts += 1
        self.status = target

    def fail(self, stage: str, kind: str, message: str) -> None:
        if self.status not in (Status.CONVERTING, Status.INDEXING, Status.ANALYZING, Status.QUEUED):
            raise InvalidTransition(f"{self.status.value} → failed")
        self.status = Status.FAILED
        self.fail_stage, self.fail_kind, self.error = stage, kind, message
        self.retrying = False

    def wait_for_ai(self) -> None:
        if self.status not in (Status.ANALYZING, Status.INDEXING, Status.QUEUED, Status.WAITAI):
            raise InvalidTransition(f"{self.status.value} → waitai")
        self.status = Status.WAITAI

    def finish(self) -> None:
        if self.status not in (Status.ANALYZING, Status.INDEXING):
            raise InvalidTransition(f"{self.status.value} → done")
        was_retrying = self.retrying
        self.status = Status.DONE
        self.fail_stage = self.fail_kind = None
        self.error = ""
        self.retrying = False
        self.recovered = was_retrying

    def requeue(self, *, retrying: bool = False) -> None:
        """다시 시도·다시 분석·확인 후 진행. 처리 중인 자료는 다시 넣지 않는다."""
        if self.status in (Status.CONVERTING, Status.INDEXING, Status.ANALYZING):
            raise InvalidTransition(f"{self.status.value} → queued")
        self.status = Status.QUEUED
        self.error = ""
        self.retrying = retrying
        self.recovered = False

    # ---- 사용자 수정 ----
    def record(self, at: int, label: str, before: Any, after: Any) -> None:
        self.history.append(HistoryEntry(at, label, str(before), str(after)))

    def override(self, name: str) -> None:
        if name not in self.overrides:
            self.overrides.append(name)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["status"] = self.status.value
        return d

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "Item":
        d = dict(d)
        d["status"] = Status(d["status"])
        d["history"] = [HistoryEntry(**h) for h in d.get("history", [])]
        d["versions"] = [Version(**v) for v in d.get("versions", [])]
        known = Item.__dataclass_fields__.keys()
        return Item(**{k: v for k, v in d.items() if k in known})


@dataclass
class Analysis:
    """AI 분석 결과(도메인 값)."""
    domain: str
    doc_type: str
    summary_short: str
    summary_long: str
    key_points: list[str]
    tags: list[str]
    confidence: float
    doc_date: int | None = None
    model: str = ""

    def normalized(self) -> "Analysis":
        dom = self.domain if self.domain in DOMAINS else "etc"
        typ = self.doc_type if self.doc_type in DOC_TYPES else "기타"
        tags = [t.strip()[:20] for t in self.tags if t and t.strip()][:6]
        conf = min(1.0, max(0.0, float(self.confidence)))
        short = self.summary_short.strip()
        if len(short) > 60:
            short = short[:58] + "…"
        return Analysis(dom, typ, short, self.summary_long.strip()[:600], [k for k in self.key_points if k][:6],
                        tags, conf, self.doc_date, self.model)


def apply_analysis(item: Item, a: Analysis) -> None:
    """분석 결과를 반영하되 사용자가 직접 고친 값은 덮어쓰지 않는다(D-13)."""
    a = a.normalized()
    for name in ("domain", "doc_type", "summary_short", "summary_long", "key_points", "tags", "doc_date"):
        if name not in item.overrides:
            setattr(item, name, getattr(a, name))
    item.confidence = 1.0 if ("domain" in item.overrides or "doc_type" in item.overrides) else a.confidence
    item.model = a.model
