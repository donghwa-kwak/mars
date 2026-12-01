"""검색·연관성이 높은 자료·AI 답변(TC-15~22)."""
from mars.application.search import AnswerQuestion, DismissRecommendation, Filters, Recommend, RelatedOf, SearchItems

from helpers import drain, ports, upload

DOCS = {
    "고객사 A 파일럿 계획서.md": "# 고객사 A 파일럿 계획서\n\n기간: 2027.01 ~ 2027.03 · 대상: 강남, 판교, 수원 지점\n\n위험: 보안 검토 지연, 외주 개발 일정",
    "파일럿 킥오프 회의록.md": "# 파일럿 킥오프 회의록\n\n결정 사항: 수원 지점부터 1월 오픈, 지점 교육은 12월\n\n할 일: 지점 교육 자료, 외주 개발 일정 확인",
    "지점 교육 자료.md": "# 지점 교육 자료\n\n교육 일정: 강남, 판교, 수원 지점 · 고객사 A 파일럿 대비",
    "치과 크라운 영수증.md": "# 치과 크라운 영수증\n\n밝은미소치과 · 크라운 1개 450,000원",
    "실손보험 청구 내역.md": "# 실손보험 청구 내역\n\n밝은미소치과 신경치료·크라운 · 청구 금액 632,000원",
    "오사카 여행 일정표.md": "# 오사카 여행 일정표\n\n난바 숙소, 교토 료칸 2박, 유니버설 스튜디오",
    "DB 인덱스 강의.md": "# DB 인덱스와 B-트리\n\n인덱스는 검색을 빠르게 하지만 쓰기 비용이 늘어난다",
}


def loaded():
    p = ports()
    for name, text in DOCS.items():
        upload(p, name, text)
    drain(p)
    return p


def ids(p, results):
    return [p.items.get(r.item.id).title for r in results]


def test_TC15_키워드_검색과_하이라이트_단어():
    p = loaded()
    pq, res = SearchItems(p).execute("오사카 숙소")
    assert ids(p, res)[0] == "오사카 여행 일정표" and set(res[0].terms) == {"오사카", "숙소"}
    assert "숙소" in res[0].snippet


def test_TC16_치과_검색이_모든_자료를_돌려주지_않는다():
    p = loaded()
    _, res = SearchItems(p).execute("치과")
    assert set(ids(p, res)) == {"치과 크라운 영수증", "실손보험 청구 내역"}


def test_TC16_한_글자_검색어_무시():
    p = loaded()
    _, res = SearchItems(p).execute("고객사 A")
    assert "오사카 여행 일정표" not in ids(p, res)


def test_TC17_필터():
    p = loaded()
    for it in p.items.all():
        if it.title.startswith("치과"):
            from mars.application.items import UpdateItemInfo
            UpdateItemInfo(p).execute(it.id, {"domain": "work"})
    _, res = SearchItems(p).execute("치과", Filters(domains=["life"]))
    assert ids(p, res) == ["실손보험 청구 내역"]


def test_TC18_검색어가_없으면_최신순():
    p = loaded()
    _, res = SearchItems(p).execute("자료 찾아줘")
    assert len(res) == len(DOCS)


def test_TC19_연관성이_높은_자료는_근거_단어_2개_이상():
    p = loaded()
    _, res = SearchItems(p).execute("킥오프")
    recs = Recommend(p).execute("킥오프", [r.item.id for r in res], [], [r.score for r in res])
    titles = [r.item.title for r in recs]
    assert titles and set(titles) <= {"고객사 A 파일럿 계획서", "지점 교육 자료"}
    assert all(len(r.words) >= 2 and 1 <= r.pct <= 99 for r in recs)
    assert "오사카 여행 일정표" not in titles


def test_TC20_관련_없음은_그_검색에서만_숨긴다():
    p = loaded()
    _, res = SearchItems(p).execute("킥오프")
    args = ([r.item.id for r in res], [], [r.score for r in res])
    first = Recommend(p).execute("킥오프", *args)[0].item.id
    DismissRecommendation(p).execute("킥오프", first)
    assert first not in [r.item.id for r in Recommend(p).execute("킥오프", *args)]
    DismissRecommendation(p).execute("킥오프", first, undo=True)
    assert first in [r.item.id for r in Recommend(p).execute("킥오프", *args)]


def test_TC21_AI_답변의_모든_문장은_출처가_있다():
    p = loaded()
    _, res = SearchItems(p).execute("오사카 숙소")
    ans = AnswerQuestion(p).execute("오사카 숙소", res)
    assert ans.sentences and all(1 <= k <= len(ans.sources) for _, k in ans.sentences)


def test_TC22_찾지_못하면_추측하지_않는다():
    p = loaded()
    _, res = SearchItems(p).execute("화성 탐사선")
    assert res == [] and AnswerQuestion(p).execute("화성 탐사선", res).sentences == []


def test_자료_상세의_관련_자료():
    p = loaded()
    plan = next(i for i in p.items.all() if i.title == "고객사 A 파일럿 계획서")
    rel = [x.title for x, _ in RelatedOf(p).execute(plan.id)]
    assert "오사카 여행 일정표" not in rel


# ---- 유사도 추천 개선(AI 판단 없이): 실제 자료에서 추천이 0개였던 문제 ----
LECTURE = {
    "제5장 네트워크 접근통제.md": "# 제5장 네트워크 접근통제\n\nRADIUS PAP CHAP EAP 인증 서버 NAS 정책\n\nIEEE 802.1X EAP 인증 흐름과 AP 연동, Wi-Fi 접속 통제\n\n" + " ".join(f"접근단어{i}" for i in range(120)),
    "제7장 무선네트워크 보안.md": "# 제7장 무선네트워크 보안\n\nIEEE 802.11i STA AP 4-way handshake PMK MIC\n\nEAP 인증 이후 Wi-Fi 암호 키 분배와 취약점 위협 MAC\n\n" + " ".join(f"무선단어{i}" for i in range(150)),
    "제6장 전송-레벨 보안.md": "# 제6장 전송-레벨 보안\n\nSSL TLS handshake Certificate CA MAC ECDH 취약점 위협\n\n" + " ".join(f"전송단어{i}" for i in range(140)),
    "분실물서비스 1차계획서.md": "# 분실물서비스 1차계획서\n\n주공정 단위시험 모듈 비용 단가 일정\n\n" + " ".join(f"일차단어{i}" for i in range(60)),
    "분실물서비스 2차계획서.md": "# 분실물서비스 2차계획서\n\n주공정 단위시험 모듈 비용 리뷰 지연 공수\n\n" + " ".join(f"이차단어{i}" for i in range(90)),
}


def lectures():
    p = ports()
    for name, text in LECTURE.items():
        upload(p, name, text)
    drain(p)
    return p


def test_긴_문서도_공통_핵심어로_추천된다():
    p = lectures()
    _, res = SearchItems(p).execute("접근통제")
    recs = Recommend(p).execute("접근통제", [r.item.id for r in res], [], [r.score for r in res])
    assert recs and recs[0].item.title == "제7장 무선네트워크 보안"
    assert {"EAP", "Wi"} & set(recs[0].words)
    assert all("분실물" not in r.item.title for r in recs)


def test_검색_결과에_이미_있는_자료도_추천된다():
    p = lectures()
    _, res = SearchItems(p).execute("분실물서비스")       # 두 계획서가 모두 결과에 나온다
    assert len(res) == 2
    recs = Recommend(p).execute("분실물서비스", [r.item.id for r in res], [res[0].item.id], [r.score for r in res])
    assert [r.item.title for r in recs] == [res[1].item.title] and recs[0].in_results
    assert recs[0].pct >= 50


def test_흔한_단어_하나만_맞는_자료는_검색_결과에서_뺀다():
    p = ports()
    upload(p, "분실물 서비스 계획서.md", "# 분실물 서비스 계획서\n\n분실물 접수와 보관 계획")
    upload(p, "네트워크 서비스 개요.md", "# 네트워크 서비스 개요\n\nDNS DHCP 서비스")
    drain(p)
    _, res = SearchItems(p).execute("분실물 서비스 계획")
    assert [r.item.title for r in res] == ["분실물 서비스 계획서"]


# ---- 연관도 검증에서 찾은 문제(2026-12-01): 복합어 중복, 영어 기능어, 흔한 단어 기준 ----
import pytest

from mars.adapters.text import SimpleTokenizer
from mars.application.search import _Corpus


class KiwiLike(SimpleTokenizer):
    """Kiwi처럼 복합어와 그 부분을 함께 돌려준다(수강신청 → 수강신청·수강·신청)."""
    PARTS = {"수강신청": ["수강", "신청"], "건강검진": ["건강", "검진"], "한강로": ["한강"]}

    def nouns(self, text):
        out = []
        for w in super().nouns(text):
            out.append(w)
            out.extend(self.PARTS.get(w, []))
        return out


def _kiwi_ports():
    """Kiwi처럼 나누는 형태소 분석 + 태그를 붙이지 않는 가짜 AI(가짜 AI의 거친 태그 규칙이 근거를 흐리지 않게)."""
    from mars.adapters.fake_ai import FakeAi

    class NoTagAi(FakeAi):
        def analyze(self, title, text, images, model):
            a = super().analyze(title, text, images, model)
            a.tags, a.summary_long = [], ""
            return a

    p = ports(ai=NoTagAi())
    p.tokenizer = KiwiLike()
    return p


def test_복합어_하나만_겹치면_연관으로_보지_않는다():
    p = _kiwi_ports()
    upload(p, "DB 정규화 과제.md", "# DB 정규화 과제\n\n수강신청 테이블을 BCNF로 분해한다. 학번 과목코드 함수 종속")
    upload(p, "수강신청 안내문.md", "# 수강신청 안내문\n\n수강신청 기간과 학점 상한, 정정 기간 안내")
    upload(p, "DB 기출.md", "# DB 기출 정리\n\nBCNF 분해 문제와 함수 종속, 정규화 단계")
    for i in range(4):
        upload(p, f"기타{i}.md", f"# 기타 자료 {i}\n\n날씨 산책 요리 음악 {i}")
    drain(p)
    db = next(i for i in p.items.all() if i.title.startswith("DB 정규화"))
    titles = [r.item.title for r in Recommend(p).execute("k", [], [db.id])]
    assert "수강신청 안내문" not in titles and "DB 기출" in titles


def test_영어_기능어는_근거가_아니다():
    p = ports()
    upload(p, "Astro paper.md", "# Galaxy survey\n\nThe gamma rays are absorbed on the way to the observer from the source at high redshift.")
    upload(p, "Transformer notes.md", "# Transformer notes\n\nThe attention is applied to the tokens from the encoder at each layer on the input.")
    for i in range(4):
        upload(p, f"other{i}.md", f"# Other {i}\n\nWeather walking cooking music {i}")
    drain(p)
    astro = next(i for i in p.items.all() if i.title.startswith("Astro"))
    assert Recommend(p).execute("k", [], [astro.id]) == []
    c = _Corpus(p, [i for i in p.items.all() if i.searchable])
    assert c._usable_words(["the", "to", "DB", "AP", "MFA", "gamma"]) == ["DB", "AP", "MFA", "gamma"]


def test_흔한_단어_기준은_자료_수의_25퍼센트():
    p = ports()
    c = _Corpus(p, [])
    c.n = 40
    c.max_df = _Corpus.common_limit(40)
    assert c.max_df == 10 and _Corpus.common_limit(7) == pytest.approx(4.2) and _Corpus.common_limit(4) == 2.4


def test_제목에_검색어가_더_많이_든_자료가_먼저():
    """회귀: ‘네트워크 접근통제’ 검색에서 제5장(제목에 둘 다)과 제7장(제목에 ‘네트워크’만)의 점수 차가 거의 없었다."""
    p = ports()
    upload(p, "제5장 네트워크 접근통제.md", "# 제5장 네트워크 접근통제\n\n접근통제 정책과 RADIUS 인증")
    upload(p, "제7장 무선네트워크 보안.md", "# 제7장 무선네트워크 보안\n\n무선 구간의 접근통제, 네트워크 접근통제와 802.1X, 접근통제 목록")
    drain(p)
    _, res = SearchItems(p).execute("네트워크 접근통제")
    assert [r.item.title for r in res][:2] == ["제5장 네트워크 접근통제", "제7장 무선네트워크 보안"]
    assert res[0].score - res[1].score > 0.01
