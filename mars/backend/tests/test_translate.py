"""외국어 자료 번역: 언어 알아보기(AI 없음) → 원할 때만 Claude 번역(작업 큐) → 번역본으로 한국어 검색, 예상 시간."""
import pytest

from mars.application.ingest import Invalid
from mars.application.items import Overview
from mars.application.pipeline import Reanalyze
from mars.application.ports import AiCall, AiLimitReached
from mars.application.search import SearchItems
from mars.application.translate import (CHUNK_CHARS, EstimateTranslation, RequestTranslation, avg_job_seconds,
                                        split_for_translation)
from mars.domain.language import lang_of

from helpers import drain, ports, upload

EN = "# Partner Review Minutes\n\nDecision: launch the pilot in Suwon on 2027-01-06.\n\nSecurity review due 2026-12-05."
JA = "予約確認書\n\nチェックイン：2026年12月20日 15:00以降\n\n露天風呂は23時まで、キャンセル料は前日80%。"


def foreign():
    p = ports()
    upload(p, "minutes.md", EN)
    upload(p, "予約.txt", JA)
    upload(p, "강의.md", "# 무선네트워크 보안\n\nIEEE 802.11i 표준과 WPA2의 4-way handshake, EAP 인증 흐름을 정리한다.")
    drain(p)
    return p


def by_title(p, start):
    return next(i for i in p.items.all() if i.title.startswith(start))


class TestLanguage:
    def test_영어_일본어_한국어(self):
        assert lang_of(EN) == "en" and lang_of(JA) == "ja"

    def test_영어_용어가_많은_한국어는_한국어(self):
        assert lang_of("IEEE 802.11i 표준과 WPA2의 4-way handshake, EAP 인증 흐름") == "ko"

    def test_글자가_없으면_모름(self):
        assert lang_of("1234 5678") == ""

    def test_정리할_때_언어를_기록한다(self):
        p = foreign()
        assert by_title(p, "minutes").lang == "en" and by_title(p, "予約").lang == "ja"
        assert by_title(p, "강의").lang == "ko"


def test_원할_때만_번역하고_원문은_그대로():
    p = foreign()
    it = by_title(p, "minutes")
    assert it.translation_status == "" and p.ai.translate_calls == 0      # 자동으로 번역하지 않는다
    RequestTranslation(p).execute(it.id)
    assert p.items.get(it.id).translation_status == "queued"
    drain(p)
    it = p.items.get(it.id)
    assert it.translation_status == "done" and it.translation.startswith("(번역본)")
    assert "Suwon" in it.text and it.status.value == "done"               # 원문·정리 상태는 그대로


def test_번역본으로_한국어_검색이_된다():
    p = foreign()
    it = by_title(p, "minutes")
    assert [r.item.id for r in SearchItems(p).execute("번역본")[1]] == []
    RequestTranslation(p).execute(it.id)
    drain(p)
    assert it.id in [r.item.id for r in SearchItems(p).execute("번역본")[1]]


def test_긴_문서는_조각으로_나눠_진행률을_남긴다():
    p = ports()
    long_text = "\n\n".join(f"Section {i}. " + "word " * 300 for i in range(12))
    upload(p, "long.md", long_text)
    drain(p)
    it = p.items.all()[0]
    parts = split_for_translation(it)
    assert len(parts) >= 2 and all(len(x) <= CHUNK_CHARS + 200 for x in parts)
    RequestTranslation(p).execute(it.id)
    drain(p)
    it = p.items.get(it.id)
    assert it.translation_progress == [len(parts), len(parts)] and p.ai.translate_calls == len(parts)
    assert ("translate.progress", {"id": it.id, "done": 1, "total": len(parts)}) in p.events.log


def test_한도에_걸리면_멈췄다가_이어서_번역한다():
    p = ports()
    upload(p, "long.md", "\n\n".join(f"Section {i}. " + "word " * 300 for i in range(12)))
    drain(p)
    it = p.items.all()[0]
    total = len(split_for_translation(it))
    p.ai.translate_limit_after = 1          # 두 번째 조각에서 한도
    RequestTranslation(p).execute(it.id)
    drain(p)
    it = p.items.get(it.id)
    assert it.translation_status == "waiting" and it.translation_progress == [1, total]
    p.clock.advance(31 * 60_000)
    drain(p)
    it = p.items.get(it.id)
    assert it.translation_status == "done" and p.ai.translate_calls == total + 1   # 끝난 조각은 다시 번역하지 않는다


def test_한국어_자료도_원하면_번역할_수_있지만_정리_중이면_안_된다():
    p = ports()
    upload(p, "a.md", "hello world")
    with pytest.raises(Invalid):
        RequestTranslation(p).execute(p.items.all()[0].id)    # 아직 정리 중


def test_번역_대기_중에_다시_분석해도_번역은_이어진다():
    p = foreign()
    it = by_title(p, "minutes")
    RequestTranslation(p).execute(it.id)
    Reanalyze(p).execute([it.id])          # 같은 자료의 작업이 합쳐져도
    drain(p)
    assert p.items.get(it.id).translation_status == "done"


class TestEstimate:
    def test_기록이_없으면_기본값으로_예상(self):
        p = foreign()
        e = EstimateTranslation(p).execute(by_title(p, "minutes").id)
        assert e["chunks"] == 1 and 3 <= e["seconds"] <= 10 and e["queueAhead"] == 0 and e["waitSeconds"] == 0
        assert e["lang"] == "en" and not e["needsConfirm"]

    def test_최근_번역_속도로_예상하고_앞선_작업만큼_기다림을_더한다(self):
        p = foreign()
        for _ in range(3):
            p.ai_log.add(AiCall(p.clock.now(), "translate", "m", 20_000, True, "2000자"))
            p.ai_log.add(AiCall(p.clock.now(), "analyze", "m", 6_000, True))
        upload(p, "x.md", "새 자료")
        upload(p, "y.md", "또 다른 자료")          # 앞에 정리 작업 2개
        e = EstimateTranslation(p).execute(by_title(p, "minutes").id)
        assert e["queueAhead"] == 2 and e["waitSeconds"] == pytest.approx(2 * avg_job_seconds(p), abs=0.2)
        assert avg_job_seconds(p) > 3
        # 기록: 2,000자에 20초 → 고정 3초를 빼면 글자당 0.0085초
        assert e["seconds"] == pytest.approx(e["chunks"] * 3 + e["chars"] * 0.0085, rel=0.05)

    def test_아주_긴_문서는_먼저_확인(self):
        p = ports()
        upload(p, "long.md", "word " * 9000)
        drain(p)
        assert EstimateTranslation(p).execute(p.items.all()[0].id)["needsConfirm"]


def test_짧은_자료_뒤에도_긴_자료_예상이_부풀지_않는다():
    """회귀: 짧은 번역 2개(4초씩) 뒤 12,654자 자료를 117초로 예상했지만 실제 35초였다."""
    p = ports()
    p.ai_log.add(AiCall(p.clock.now(), "translate", "m", 4_000, True, "546자"))
    p.ai_log.add(AiCall(p.clock.now(), "translate", "m", 4_000, True, "168자"))
    upload(p, "long.md", "\n\n".join("Rule. " + "word " * 300 for _ in range(8)))
    drain(p)
    e = EstimateTranslation(p).execute(p.items.all()[0].id)
    assert e["chars"] > 12000 and 25 <= e["seconds"] <= 60


def test_진행_상황에_남은_정리_시간_예상():
    p = ports()
    for _ in range(3):
        p.ai_log.add(AiCall(p.clock.now(), "analyze", "m", 9_000, True))
    upload(p, "a.md", "가")
    upload(p, "b.md", "나")
    ov = Overview(p).execute()
    assert ov["queue"] == 2 and ov["eta"]["seconds"] == pytest.approx(2 * (9 + 2), abs=2)
