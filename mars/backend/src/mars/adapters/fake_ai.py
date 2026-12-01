"""가짜 AI(AI_PROVIDER=fake): 구독 없이 전체 흐름을 돌려보고 테스트하는 데 쓴다. 프로토타입의 규칙 분류를 그대로 옮겼다."""
from __future__ import annotations

import re

from mars.application.ports import AiLimitReached
from mars.domain.model import Analysis

RULES = [
    (r"영수증|청구|요금|결제|견적|receipt", "life", "영수증·청구서"), (r"계약|약관|보증", "life", "계약서"),
    (r"회의|미팅|meeting", "work", "회의록"), (r"보고서|report", "work", "보고서"), (r"기획|제안", "work", "기획·제안서"),
    (r"매출|데이터|\.xlsx$|\.csv$", "work", "데이터·표"), (r"강의|슬라이드|lecture", "school", "강의자료"),
    (r"과제|레포트|assignment", "school", "과제"), (r"시험|기출|중간|기말", "school", "시험"),
    (r"장학|수강|휴학|졸업", "school", "학사·행정"), (r"논문|paper", "school", "논문·참고문헌"),
    (r"여행|항공|숙소|호텔", "life", "여행·예약"), (r"건강|병원|처방", "life", "건강·의료"),
    (r"youtube\.com|youtu\.be", "etc", "영상"), (r"^https?:", "etc", "기사"),
    (r"screenshot|스크린샷|캡처|kakaotalk", "etc", "SNS 캡처"),
]
TAG_RULES = [
    ("마케팅", ["마케팅", "광고", "브랜드", "이벤트", "고객", "구독", "인플루언서"]),
    ("AI·검색", ["AI", "벡터", "RAG", "형태소", "에이전트", "자료 정리"]),
    ("데이터", ["데이터", "매출", "시트", "통계", "재고", "DB", "리스트", "조사"]),
    ("개발", ["Docker", "Three.js", "운영체제", "네트워크", "알고리즘", "ERP", "DB"]),
    ("돈", ["영수증", "청구서", "요금", "가계부", "연말정산", "적금", "카드", "경비", "예산", "관리비", "장학금"]),
    ("여행·출장", ["제주", "오사카", "교토", "항공권", "숙소", "출장"]), ("건강", ["건강", "처방", "접종", "치과", "병원"]),
    ("계약", ["계약", "약관", "보증", "증권", "비밀유지", "약정"]),
    ("일정·마감", ["일정", "신청", "범위", "기말", "중간고사", "수강", "만기", "졸업", "마감"]),
]


class FakeAi:
    name = "가짜 AI(테스트용)"

    def __init__(self) -> None:
        self.limit_once = False    # 테스트: 다음 호출에서 한도 오류를 흉내
        self.calls = 0
        self.translate_calls = 0
        self.translate_limit_after: int | None = None   # 테스트: 이 횟수 뒤 번역 호출에서 한도

    def analyze(self, title: str, text: str, images: list[bytes], model: str) -> Analysis:
        self.calls += 1
        if self.limit_once:
            self.limit_once = False
            raise AiLimitReached(None)
        key = title + " " + text[:300]
        dom, typ, conf = "etc", "기타", 0.45
        for pat, d, t in RULES:
            if re.search(pat, key, re.I):
                dom, typ, conf = d, t, 0.85
                break
        else:
            if text and not images:
                dom, typ, conf = "etc", "아이디어·메모", 0.7
            if images and not text.strip():
                dom, typ, conf = "etc", "사진 기록", 0.5
        tags = [name for name, words in TAG_RULES if any(w in key for w in words)] or [typ.split("·")[0]]
        lines = [re.sub(r"^[#>*\-\s]+|\[[ xX]\]\s*|[*`]", "", ln).strip() for ln in re.split(r"\n+", text)]
        flat = [ln for ln in lines if ln and ln != title]
        first = flat[0] if flat else f"'{title}'을(를) {typ}(으)로 분류했습니다"
        return Analysis(dom, typ, first, " ".join(flat[:3])[:240] or first, flat[:3] or ["핵심 내용 요약"], tags[:4], conf,
                        None, "fake")

    def answer(self, question: str, sources: list[tuple[str, str]], model: str) -> str:
        self.calls += 1
        lines = []
        for i, (title, text) in enumerate(sources[:3], 1):
            first = text.strip().split("\n")[0][:160] if text.strip() else title
            lines.append(f"- {title}: {first} [{i}]")
        return "\n".join(lines)

    def translate(self, text: str, source_lang: str, model: str) -> str:
        self.translate_calls += 1
        if self.translate_limit_after is not None and self.translate_calls > self.translate_limit_after:
            self.translate_limit_after = None
            raise AiLimitReached(None)
        return "(번역본) " + text

    def probe(self) -> bool:
        return True
