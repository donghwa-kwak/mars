"""최근 검색 기록(FR-SRC-17·18): 실수로 닫아도 방금 검색한 것과 열어 본 자료를 바로 다시 꺼낸다."""
import pytest

from mars.application.history import (ClearSearches, DeleteSearch, ListSearches, RecordOpened, RecordSearch,
                                      MAX_OPENED, MAX_RECORDS)
from mars.application.items import SaveSettings, TrashItems

from helpers import drain, ports, upload


def loaded():
    p = ports()
    upload(p, "오사카 여행 일정표.md", "# 오사카 여행 일정표\n\n난바 숙소, 교토 료칸")
    upload(p, "치과 영수증.md", "# 치과 영수증\n\n크라운 450,000원")
    drain(p)
    return p


def test_TC29_검색하면_기록이_남고_최근_순으로_보인다():
    p = loaded()
    a = RecordSearch(p).execute("오사카", {}, 1)
    p.clock.advance(1000)
    b = RecordSearch(p).execute("치과", {"domain": ["life"]}, 1)
    assert [r.query for r, _ in ListSearches(p).execute()] == ["치과", "오사카"]
    assert b.filters == {"domain": ["life"]} and a.count == 1


def test_같은_검색은_하나로_합치고_맨_위로():
    p = loaded()
    first = RecordSearch(p).execute("오사카", {}, 1)
    p.clock.advance(1000)
    RecordSearch(p).execute("치과", {}, 1)
    p.clock.advance(1000)
    again = RecordSearch(p).execute("  오사카  ", {}, 2)
    rows = ListSearches(p).execute()
    assert [r.query for r, _ in rows] == ["오사카", "치과"] and again.id == first.id and rows[0][0].count == 2


def test_필터가_다르면_다른_기록():
    p = loaded()
    RecordSearch(p).execute("영수증", {}, 1)
    RecordSearch(p).execute("영수증", {"fmt": "pdf"}, 0)
    assert len(ListSearches(p).execute()) == 2


def test_열어_본_자료를_기억해서_바로_다시_연다():
    p = loaded()
    r = RecordSearch(p).execute("오사카", {}, 1)
    osaka = next(i for i in p.items.all() if i.title.startswith("오사카"))
    RecordOpened(p).execute(r.id, osaka.id)
    RecordOpened(p).execute(r.id, osaka.id)          # 같은 자료는 한 번만, 맨 앞으로
    (rec, items), = ListSearches(p).execute()
    assert [i.id for i in items] == [osaka.id]


def test_열어_본_자료는_최근_것만_남긴다():
    p = ports()
    for i in range(MAX_OPENED + 2):
        upload(p, f"자료{i}.md", f"내용 {i}")
    drain(p)
    r = RecordSearch(p).execute("자료", {}, MAX_OPENED + 2)
    ids = [i.id for i in sorted(p.items.all(), key=lambda x: x.id)]
    for i in ids:
        RecordOpened(p).execute(r.id, i)
    (_, items), = ListSearches(p).execute()
    assert len(items) == MAX_OPENED and items[0].id == ids[-1]


def test_삭제된_자료는_기록에서_보이지_않는다():
    p = loaded()
    r = RecordSearch(p).execute("치과", {}, 1)
    dental = next(i for i in p.items.all() if i.title.startswith("치과"))
    RecordOpened(p).execute(r.id, dental.id)
    TrashItems(p).execute([dental.id])
    (_, items), = ListSearches(p).execute()
    assert items == []


def test_기록은_최근_N개만_보관():
    p = ports()
    for i in range(MAX_RECORDS + 5):
        RecordSearch(p).execute(f"검색{i}", {}, 0)
        p.clock.advance(10)
    rows = ListSearches(p).execute(limit=100)
    assert len(rows) == MAX_RECORDS and rows[0][0].query == f"검색{MAX_RECORDS + 4}"


def test_TC30_하나_지우기와_모두_지우기():
    p = loaded()
    a = RecordSearch(p).execute("오사카", {}, 1)
    RecordSearch(p).execute("치과", {}, 1)
    DeleteSearch(p).execute(a.id)
    assert [r.query for r, _ in ListSearches(p).execute()] == ["치과"]
    ClearSearches(p).execute()
    assert ListSearches(p).execute() == []


def test_기록_저장을_끄면_남기지_않는다():
    p = loaded()
    SaveSettings(p).execute({"saveSearchHistory": False})
    assert RecordSearch(p).execute("오사카", {}, 1) is None
    assert ListSearches(p).execute() == []


def test_빈_검색어는_남기지_않는다():
    p = loaded()
    assert RecordSearch(p).execute("   ", {}, 0) is None


def test_없는_기록에_열어_본_자료를_더하면_무시():
    p = loaded()
    RecordOpened(p).execute("없는기록", "it1")       # 기록을 지운 뒤 늦게 온 요청
    assert ListSearches(p).execute() == []
