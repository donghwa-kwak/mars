import pytest

from mars.domain.model import STEP_ANALYZE, STEP_CONVERT, STEP_INDEX, Analysis, InvalidTransition, Item, Status, apply_analysis
from mars.domain import policies as P
from mars.domain.query import parse_query, strip_josa

NOW = 1_764_300_000_000  # 2025-11-28


def item(**kw):
    return Item(id="a", title="보고서", fmt="docx", saved_at=NOW, **kw)


class TestStateMachine:
    def test_정상_흐름(self):
        it = item()
        it.start(STEP_CONVERT)
        assert it.status == Status.CONVERTING and it.attempts == 1
        it.start(STEP_INDEX)
        it.start(STEP_ANALYZE)
        it.finish()
        assert it.status == Status.DONE

    def test_완료된_자료를_파일_읽기부터_시작할_수_없다(self):
        it = item(status=Status.DONE)
        with pytest.raises(InvalidTransition):
            it.start(STEP_CONVERT)

    def test_다시_시도에_성공하면_recovered(self):
        it = item()
        it.start(STEP_CONVERT)
        it.fail("converting", "corrupt", "x")
        it.requeue(retrying=True)
        it.start(STEP_CONVERT)
        it.start(STEP_INDEX)
        it.finish()
        assert it.recovered and not it.retrying and it.attempts == 2

    def test_처리_중인_자료는_다시_넣지_않는다(self):
        it = item(status=Status.ANALYZING)
        with pytest.raises(InvalidTransition):
            it.requeue()

    def test_AI_대기는_검색_가능(self):
        it = item(status=Status.INDEXING)
        it.wait_for_ai()
        assert it.searchable


class TestAnalysis:
    def test_직접_고친_값은_덮어쓰지_않는다(self):
        it = item(domain="work", overrides=["domain"])
        apply_analysis(it, Analysis("life", "영수증·청구서", "요약", "긴 요약", [], ["돈"], 0.9))
        assert it.domain == "work" and it.doc_type == "영수증·청구서" and it.confidence == 1.0

    def test_목록_밖의_값은_기타로(self):
        a = Analysis("moon", "외계 문서", "x" * 100, "", [], [], 3.0).normalized()
        assert (a.domain, a.doc_type, a.confidence) == ("etc", "기타", 1.0)
        assert len(a.summary_short) <= 60

    def test_직렬화_왕복(self):
        it = item(tags=["a"])
        it.record(NOW, "제목", "a", "b")
        assert Item.from_dict(it.to_dict()) == it


class TestPolicies:
    @pytest.mark.parametrize("name,fmt", [("a.HWPX", "hwp"), ("b.jpeg", "jpg"), ("c.markdown", "md"), ("d", "file")])
    def test_형식(self, name, fmt):
        assert P.fmt_of(name) == fmt

    def test_숨김_파일(self):
        assert P.is_hidden_path("폴더/.DS_Store") and P.is_hidden_path(".git/config")
        assert not P.is_hidden_path("폴더/보고서.docx")

    def test_민감한_이름(self):
        assert P.is_sensitive_name("신분증 사본.jpg") and not P.is_sensitive_name("회의록.docx")

    def test_같은_이름_판단(self):
        old = item(original_name="보고서.docx", sha256="x")
        assert P.is_same_name_candidate("보고서.DOCX", "y", old)
        assert not P.is_same_name_candidate("보고서.docx", "x", old)  # 내용까지 같으면 중복

    def test_ZIP_안_이름_겹침(self):
        assert P.unique_names(["a.pdf", "A.pdf", "a.pdf", "b"]) == ["a.pdf", "A (2).pdf", "a (3).pdf", "b"]

    def test_내려받기_이름의_경로_문자_제거(self):
        it = Item(id="a", title='a/b:c*?"<>|', fmt="docx", saved_at=NOW)
        assert "/" not in P.download_name(it) and ":" not in P.download_name(it)

    def test_메모_제목(self):
        assert P.title_from_text("# 할 일\n- a") == "할 일"
        assert P.title_from_text("- [ ] 우유 사기") == "우유 사기"


class TestQuery:
    def test_조사처럼_끝나는_명사는_자르지_않는다(self):
        # 프로토타입 버그: "치과"가 "치"가 되어 모든 자료가 나왔다
        assert strip_josa("치과") == "치과" and strip_josa("결과") == "결과"
        assert strip_josa("치과를") == "치과"
        assert parse_query("치과 비용", NOW).terms == ["치과", "비용"]

    def test_한_글자_검색어는_무시(self):
        # 프로토타입 버그: "고객사 A"의 A가 모든 자료와 맞았다
        assert parse_query("고객사 A", NOW).terms == ["고객사"]

    def test_기간_형식_카테고리(self):
        pq = parse_query("지난달 회사 엑셀 매출", NOW)
        assert pq.period.label == "2025.10" and pq.formats == ["xlsx", "csv"] and pq.domain == "work"
        assert pq.terms == ["매출"]

    def test_불용어(self):
        assert parse_query("오사카 여행 자료 찾아줘", NOW).terms == ["오사카", "여행"]

    def test_1월의_지난달은_작년_12월(self):
        jan = 1_767_225_600_000 + 86_400_000 * 5   # 2026-01-06
        assert parse_query("지난달", jan).period.label == "2025.12"
