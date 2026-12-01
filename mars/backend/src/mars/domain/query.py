"""검색 질문 해석: 기간·파일 형식·카테고리 조건과 검색어를 나눈다(11장)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

STOP = {"찾아줘", "보여줘", "관련", "자료", "저장한", "지난번", "거", "것", "좀", "다", "있는", "했던", "본", "나", "내",
        "정리해줘", "알려줘", "언제야", "어디", "뭐였지", "요약해줘", "뭐야", "어떻게", "했지", "있었지", "찾기"}
JOSA = re.compile(r"(으로|에서|에게|까지|부터|하고|이랑|은|는|이|가|을|를|에|의|로|와|과|도|만|야)$")
NOUN_ENDS_LIKE_JOSA = re.compile(r"(치과|성과|결과|효과|학과|교과|외과|내과|사과|문과|이과)$")

SYNONYMS: dict[str, list[str]] = {
    "돈": ["영수증", "청구서", "요금", "금액", "가계부", "결제"], "병원비": ["병원", "진료비", "치과", "본인 부담금"],
    "마케팅": ["광고", "브랜드", "캠페인", "인플루언서"], "여행": ["제주", "오사카", "교토", "항공권", "숙소"],
    "미팅": ["회의", "미팅"], "회의": ["회의록", "미팅"], "시험": ["중간고사", "기말", "시험 범위", "기출"],
    "계약": ["계약서", "약관", "증권", "보증금"], "결정": ["결정 사항", "합의"], "만료": ["만료", "계약 기간", "만기"],
}


def strip_josa(word: str) -> str:
    """조사 떼기. 조사처럼 끝나는 명사(치과 등)는 그대로, 떼고 한 글자만 남으면 원래 말."""
    if NOUN_ENDS_LIKE_JOSA.search(word):
        return word
    base = JOSA.sub("", word)
    return base if len(base) >= 2 else word


@dataclass
class Period:
    label: str
    start: int  # epoch ms, 포함
    end: int    # epoch ms, 제외


@dataclass
class ParsedQuery:
    text: str
    terms: list[str] = field(default_factory=list)
    groups: list[list[str]] = field(default_factory=list)   # 띄어 쓴 말 하나 → 그 말에서 나온 검색어들
    period: Period | None = None
    formats: list[str] | None = None
    format_label: str | None = None
    domain: str | None = None

    def understood(self) -> list[str]:
        """화면의 ‘이렇게 이해했어요’."""
        out = []
        if self.period:
            out.append(f"기간 {self.period.label}")
        if self.format_label:
            out.append(f"형식 {self.format_label}")
        if self.domain:
            out.append({"work": "회사", "school": "학교", "life": "생활", "etc": "스크랩"}[self.domain])
        if self.terms:
            out.append("검색어 " + ", ".join(self.terms))
        return out


def _ms(dt: datetime) -> int:
    return int(dt.timestamp() * 1000)


def _month_period(year: int, month: int) -> Period:
    start = datetime(year, month, 1, tzinfo=timezone.utc)
    end = datetime(year + (month == 12), 1 if month == 12 else month + 1, 1, tzinfo=timezone.utc)
    return Period(f"{year}.{month:02d}", _ms(start), _ms(end))


def _year_period(year: int) -> Period:
    return Period(f"{year}년", _ms(datetime(year, 1, 1, tzinfo=timezone.utc)), _ms(datetime(year + 1, 1, 1, tzinfo=timezone.utc)))


def default_tokenize(word: str) -> list[str]:
    b = strip_josa(word)
    return [b] if len(b) >= 2 else []


def parse_query(q: str, now_ms: int, tokenize: Callable[[str], list[str]] = default_tokenize) -> ParsedQuery:
    now = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc)
    pq = ParsedQuery(text=q.strip())
    for w in q.split():
        b = strip_josa(w)
        if re.match(r"^(지난달|저번달)", w):
            y, m = (now.year - 1, 12) if now.month == 1 else (now.year, now.month - 1)
            pq.period = _month_period(y, m)
        elif w.startswith("이번달"):
            pq.period = _month_period(now.year, now.month)
        elif w.startswith("올해"):
            pq.period = _year_period(now.year)
        elif w.startswith("작년"):
            pq.period = _year_period(now.year - 1)
        elif re.match(r"^(엑셀|excel)", b, re.I):
            pq.formats, pq.format_label = ["xlsx", "csv"], "Excel"
        elif re.match(r"^pdf", b, re.I):
            pq.formats, pq.format_label = ["pdf"], "PDF"
        elif re.match(r"^(한글$|hwp)", b, re.I):
            pq.formats, pq.format_label = ["hwp"], "한글"
        elif re.match(r"^(사진|캡처|스크린샷|이미지)", b):
            pq.formats, pq.format_label = ["jpg"], "이미지"
        elif b.startswith("유튜브"):
            pq.formats, pq.format_label = ["yt"], "유튜브"
        elif b == "회사":
            pq.domain = "work"
        elif b == "학교":
            pq.domain = "school"
        elif b == "생활":
            pq.domain = "life"
        elif w in STOP or b in STOP:
            continue
        else:
            group = []
            for t in tokenize(w):
                # 한 글자 검색어(고객사 A의 A 등)는 거의 모든 자료에 있어 조건으로 쓰지 않는다
                if len(t) >= 2 and t not in STOP and t not in group:
                    group.append(t)
                    if t not in pq.terms:
                        pq.terms.append(t)
            if group:
                pq.groups.append(group)
    return pq


def expand(term: str) -> list[str]:
    return SYNONYMS.get(term.lower(), [])
