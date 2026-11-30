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
