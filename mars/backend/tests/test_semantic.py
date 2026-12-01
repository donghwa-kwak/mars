"""의미 검색(bge-m3) 켜기: 색인만 다시 만들기(AI 재분석 없음), 모델이 없을 때 버티기, 뜻이 비슷한 자료 추천."""
from mars.application.pipeline import ProcessJob
from mars.application.search import Recommend, SearchItems
from mars.domain.model import STEP_REINDEX, Status

from helpers import drain, ports, upload


class TopicEmbedder:
    """주제어로 벡터를 정하는 가짜 의미 모델: 언어·표현이 달라도 같은 주제면 같은 방향."""
    meaningful = True
    dim = 4
    TOPICS = [("장학금", "졸업", "수강", "scholarship", "graduation", "학사"), ("치과", "dental", "보험"), ("파일럿", "pilot", "Suwon")]

    def __init__(self):
        self.broken = False

    def embed(self, texts):
        if self.broken:
            raise ConnectionError("embedder down")
        out = []
        for t in texts:
            v = [0.0] * 4
            for k, words in enumerate(self.TOPICS):
                if any(w.lower() in t.lower() for w in words):
                    v[k] = 1.0
            if not any(v):
                v[3] = 1.0
            out.append(v)
        return out


def semantic_ports():
    return ports(embedder=TopicEmbedder())


def test_색인만_다시_만들면_AI를_부르지_않고_상태도_그대로():
    p = ports()
    upload(p, "a.md", "# 회의록\n\n결정 사항")
    drain(p)
    calls, it = p.ai.calls, p.items.all()[0]
    p.index.replace(it.id, [])                       # 임베딩 모델이 바뀌어 색인을 비운 상태
    p.jobs.push(it.id, STEP_REINDEX)
    drain(p)
    after = p.items.get(it.id)
    assert p.ai.calls == calls and after.status == Status.DONE and after.summary_short == it.summary_short
    assert p.index.chunks(it.id)                     # 다시 검색된다


def test_의미_모델이_꺼져도_정리와_키워드_검색은_된다():
    p = semantic_ports()
    p.embedder.broken = True
    upload(p, "치과 영수증.md", "# 치과 영수증\n\n크라운 450,000원")
    drain(p)
    assert p.items.all()[0].status == Status.DONE
    assert [r.item.title for r in SearchItems(p).execute("크라운")[1]] == ["치과 영수증"]


def test_단어가_달라도_뜻이_비슷하면_추천한다():
    p = semantic_ports()
    upload(p, "장학금 신청서.md", "# 장학금 신청서\n\n국가장학금 1유형 신청, 서류 제출 기한 1월 15일")
    upload(p, "졸업요건 안내.md", "# 졸업요건 안내\n\n총 130학점, 졸업작품 발표, 영어 인증")
    upload(p, "Graduation checklist.md", "# Graduation checklist\n\nCredits, capstone presentation, English test")
    upload(p, "치과 영수증.md", "# 치과 영수증\n\n크라운 450,000원")
    for i in range(3):
        upload(p, f"기타{i}.md", f"# 기타 {i}\n\n날씨 산책 {i}")
    drain(p)
    s = next(i for i in p.items.all() if i.title.startswith("장학금"))
    recs = Recommend(p).execute("k", [], [s.id])
    titles = {r.item.title for r in recs}
    assert {"졸업요건 안내", "Graduation checklist"} <= titles and "치과 영수증" not in titles
    assert all(r.semantic for r in recs if r.item.title == "Graduation checklist")


def test_뜻만_비슷하고_약하면_추천하지_않는다():
    p = semantic_ports()
    upload(p, "치과 영수증.md", "# 치과 영수증\n\n크라운 450,000원")
    upload(p, "날씨.md", "# 날씨\n\n맑음")
    drain(p)
    s = next(i for i in p.items.all() if i.title.startswith("치과"))
    assert Recommend(p).execute("k", [], [s.id]) == []
