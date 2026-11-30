"""올리기 → 정리 → 검색까지의 흐름(TC-01~10, 13~14, 26~28 대응)."""
import io
import zipfile

import pytest

from mars.application.ingest import (Conflict, DecideSensitive, EditText, Invalid, PasteContent, ReplaceFile,
                                     ResolveSameName, SaveNote, UploadedFile, UploadFiles)
from mars.application.items import DownloadOriginals, Overview, RestoreItems, TrashItems, UpdateItemInfo
from mars.application.pipeline import ProbeAi, Reanalyze, RetryFailed, RetryItem
from mars.domain.model import Status

from helpers import drain, ports, upload


def test_TC01_같은_내용은_중복으로_알려준다():
    p = ports()
    upload(p, "회의록.md", "# 주간 회의록\n\n결정 사항: 일정 확정")
    r = upload(p, "다른이름.md", "# 주간 회의록\n\n결정 사항: 일정 확정")
    assert r.created == [] and r.duplicates[0]["existingId"] == "it1"


def test_TC02_같은_이름_다른_내용은_묻는다_그리고_새_버전으로_묶기():
    p = ports()
    upload(p, "보고서.md", "# 보고서\n\n1차 초안 내용")
    drain(p)
    r = upload(p, "보고서.md", "# 보고서\n\n2차 수정본 내용")
    assert r.same_name == [{"name": "보고서.md", "newId": "it2", "existingId": "it1"}]
    assert drain(p) == 0                      # 답하기 전에는 작업 큐에 넣지 않는다
    assert p.items.get("it2").status == Status.QUEUED
    ResolveSameName(p).execute("it2", "version")
    drain(p)
    old, new = p.items.get("it1"), p.items.get("it2")
    assert old.superseded_by == "it2" and old.version_group_id == new.version_group_id == "it1"
    assert new.status == Status.DONE and not old.searchable and new.searchable


def test_TC02_별개_자료로_저장하면_제목에_번호():
    p = ports()
    upload(p, "보고서.md", "a")
    drain(p)
    upload(p, "보고서.md", "b")
    ResolveSameName(p).execute("it2", "separate")
    assert p.items.get("it2").title == "보고서 (2)"


def test_TC02_취소하면_원본까지_지운다():
    p = ports()
    upload(p, "보고서.md", "a")
    upload(p, "보고서.md", "b")
    sha = p.items.get("it2").sha256
    assert ResolveSameName(p).execute("it2", "cancel") is None
    assert p.items.get("it2") is None and not p.blobs.exists(sha)


def test_TC03_크기_초과와_숨김_파일():
    p = ports()
    s = p.settings.load()
    s.max_file_mb = 1
    p.settings.save(s)
    r = UploadFiles(p).execute([UploadedFile("big.pdf", b"x" * (2 * 1024 * 1024)),
                                UploadedFile(".DS_Store", b"x", rel_path="폴더/.DS_Store"),
                                UploadedFile("a.txt", b"hello", rel_path="폴더/a.txt")])
    assert r.rejected[0]["name"] == "big.pdf" and len(r.created) == 1
    assert p.items.get(r.created[0]).source == "folder"


def test_TC04_민감한_이름은_확인을_기다린다():
    p = ports()
    r = upload(p, "신분증 사본.jpg", b"\xff\xd8fakejpeg")
    it = p.items.get(r.created[0])
    assert it.status == Status.HELD and drain(p) == 0
    DecideSensitive(p).execute(it.id, exclude=True)
    drain(p)
    it = p.items.get(it.id)
    assert it.status == Status.DONE and it.ai_excluded and p.ai.calls == 0   # AI로 보내지 않았다


def test_TC05_정리가_끝나면_분류_요약_태그():
    p = ports()
    upload(p, "주간 회의록.txt", "주간 회의록\n\n결정 사항: 수원 지점부터 오픈\n\n할 일: 교육 자료 완성")
    drain(p)
    it = p.items.get("it1")
    assert it.status == Status.DONE and it.domain == "work" and it.doc_type == "회의록"
    assert it.summary_short and it.doc_date == it.saved_at
    assert ("item.changed", {"id": "it1"}) in p.events.log


def test_TC06_암호_파일은_실패_다시_시도_파일_바꾸기():
    p = ports()
    upload(p, "공문.pdf", b"%PDF-1.7\n/Encrypt 1 0 R\n")
    drain(p)
    it = p.items.get("it1")
    assert it.status == Status.FAILED and it.fail_kind == "encrypted" and "암호" in it.error
    RetryItem(p).execute("it1")
    drain(p)
    assert p.items.get("it1").status == Status.FAILED and p.items.get("it1").attempts == 2
    ReplaceFile(p).execute("it1", UploadedFile("공문.txt", "공문 내용 협조 요청".encode()))
    drain(p)
    it = p.items.get("it1")
    assert it.status == Status.DONE and it.recovered and it.fmt == "txt"


def test_TC07_실패_모두_다시_시도():
    p = ports()
    upload(p, "a.docx", b"not a zip")
    upload(p, "b.pptx", b"also bad")
    drain(p)
    assert RetryFailed(p).execute() == 2
    assert all(i.retrying for i in p.items.all())


def test_TC09_AI_한도에_걸리면_검색은_되고_나중에_이어간다():
    p = ports()
    p.ai.limit_once = True
    upload(p, "오사카 여행 일정표.md", "# 오사카 여행 일정표\n\n난바 숙소, 교토 료칸")
    drain(p)
    it = p.items.get("it1")
    assert it.status == Status.WAITAI and it.searchable
    ov = Overview(p).execute()
    assert ov["ai"]["paused"] and ov["ai"]["failed5h"] == 1
    from mars.application.search import SearchItems
    assert [r.item.id for r in SearchItems(p).execute("오사카")[1]] == ["it1"]
    p.clock.advance(31 * 60_000)        # 한도가 풀린 뒤
    drain(p)
    assert p.items.get("it1").status == Status.DONE and not Overview(p).execute()["ai"]["paused"]


def test_TC10_지금_다시_시도():
    p = ports()
    p.ai.limit_once = True
    upload(p, "메모.md", "내용")
    drain(p)
    assert ProbeAi(p).execute()
    drain(p)
    assert p.items.get("it1").status == Status.DONE


def test_TC11_메모_편집은_새_버전과_충돌_검사():
    p = ports()
    it = SaveNote(p).execute("", "# 할 일\n\n- [ ] 우유")
    drain(p)
    assert p.items.get(it.id).title == "할 일"
    EditText(p).execute(it.id, None, "# 할 일\n\n- [x] 우유", base=0)
    with pytest.raises(Conflict):
        EditText(p).execute(it.id, None, "다른 창", base=0)
    drain(p)
    it = p.items.get(it.id)
    assert len(it.versions) == 1 and it.versions[0].text.endswith("[ ] 우유") and it.status == Status.DONE


def test_빈_메모는_저장하지_않는다():
    with pytest.raises(Invalid):
        SaveNote(ports()).execute("", "   ")


def test_TC12_고친_정보는_다시_분석해도_유지():
    p = ports()
    upload(p, "회의록.md", "회의 내용")
    drain(p)
    UpdateItemInfo(p).execute("it1", {"domain": "school", "title": "동아리 회의"})
    Reanalyze(p).execute(["it1"])
    drain(p)
    it = p.items.get("it1")
    assert it.domain == "school" and it.title == "동아리 회의" and it.confidence == 1.0
    assert [h.field for h in it.history] == ["제목", "카테고리"] or [h.field for h in it.history] == ["카테고리", "제목"]


def test_TC23_삭제와_되돌리기():
    p = ports()
    upload(p, "a.md", "a")
    upload(p, "b.md", "b")
    drain(p)
    assert TrashItems(p).execute(["it1", "it2"]) == 2
    assert p.items.all() == []
    assert RestoreItems(p).execute(["it1", "it2"]) == 2 and len(p.items.all()) == 2


def test_TC24_여러_원본은_ZIP_이름_겹침은_번호():
    p = ports()
    upload(p, "a.md", "첫째")
    upload(p, "폴더/a.md", "둘째", rel_path="폴더/a.md")
    d = DownloadOriginals(p).execute(["it1", "it2"])
    assert d.filename.startswith("MARS_원본_2개_") and d.filename.endswith(".zip")
    names = zipfile.ZipFile(io.BytesIO(d.data)).namelist()
    assert names == ["a.md", "a (2).md"]


def test_붙여넣기_링크와_글():
    p = ports()
    a = PasteContent(p).execute("https://youtu.be/abc")
    b = PasteContent(p).execute("오늘 할 일\n장보기")
    drain(p)
    assert p.items.get(a.id).fmt == "yt" and p.items.get(b.id).fmt == "note"
    assert p.items.get(b.id).title == "오늘 할 일"


def test_한글_hwpx_읽기():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Contents/section0.xml",
                   '<hs:sec xmlns:hs="h" xmlns:hp="p"><hp:p><hp:run><hp:t>협조 요청 공문</hp:t></hp:run></hp:p>'
                   '<hp:p><hp:run><hp:t>기한: 12월 5일</hp:t></hp:run></hp:p></hs:sec>')
    p = ports()
    upload(p, "공문.hwpx", buf.getvalue())
    drain(p)
    it = p.items.get("it1")
    assert it.status == Status.DONE and it.pages == [["협조 요청 공문", "기한: 12월 5일"]]


def test_사진은_AI가_보고_요약이_본문이_된다():
    p = ports()
    upload(p, "KakaoTalk_캡처.png", b"\x89PNG fake")
    drain(p)
    it = p.items.get("it1")
    assert it.status == Status.DONE and it.doc_type == "SNS 캡처" and it.pages[0][0] == it.title


def test_worker_AI_답변_경로():
    """회귀: worker의 /ai/answer가 422를 돌려 AI 답변이 늘 대체 문장으로 나왔다."""
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from mars.worker import create_worker_app
    c = TestClient(create_worker_app(ports()))
    r = c.post("/ai/answer", json={"question": "q", "sources": [["제목", "본문 첫 줄"]], "model": "m"})
    assert r.status_code == 200 and "[1]" in r.json()["text"]


def test_AI_호출은_이벤트_루프_밖에서():
    """회귀: async 경로 안에서 asyncio.run을 부르는 AI 어댑터가 늘 실패(503)했다."""
    pytest.importorskip("fastapi")
    import asyncio
    from fastapi.testclient import TestClient
    from mars.worker import create_worker_app

    class LoopAi:
        name = "루프를 쓰는 AI"
        def answer(self, q, sources, model):
            return asyncio.run(asyncio.sleep(0, result="답 [1]"))
        def probe(self):
            return True
    c = TestClient(create_worker_app(ports(ai=LoopAi())))
    r = c.post("/ai/answer", json={"question": "q", "sources": [["t", "b"]]})
    assert r.status_code == 200 and r.json()["text"] == "답 [1]"
