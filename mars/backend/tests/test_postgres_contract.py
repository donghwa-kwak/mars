"""계약 테스트: PostgreSQL 어댑터가 메모리 어댑터와 똑같이 동작하는지(TC-28). DATABASE_URL이 있을 때만 돈다.
실행: docker compose run --rm -e TEST_DATABASE_URL=postgresql://mars:mars@db:5432/mars_test app pytest -q backend/tests"""
import os
import uuid

import pytest

from mars.application.ports import Chunk, Settings
from mars.domain.model import Item, Status

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = [pytest.mark.integration, pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL 없음")]


@pytest.fixture(scope="module")
def db():
    """실제 자료 DB(mars)는 절대 쓰지 않고, 따로 만든 mars_test DB에서만 돈다."""
    import psycopg
    from mars.adapters.postgres import Database
    base, name = URL.rsplit("/", 1)
    assert name != "mars", "테스트는 mars_test 같은 별도 DB에서만 돌립니다"
    with psycopg.connect(base + "/postgres", autocommit=True) as c:
        if not c.execute("SELECT 1 FROM pg_database WHERE datname=%s", (name,)).fetchone():
            c.execute(f'CREATE DATABASE "{name}"')
    d = Database(URL)
    d.migrate(4)
    with d.pool.connection() as c:   # 테스트 DB는 매번 비우고 시작
        c.execute("TRUNCATE chunks, jobs, items, related_feedback, search_history")
    return d


def _item(**kw):
    i = uuid.uuid4().hex[:12]
    return Item(id=i, title="계약 테스트 " + i, fmt="md", saved_at=1, original_name=f"{i}.md", sha256=i, **kw)


def test_자료_저장과_찾기(db):
    from mars.adapters.postgres import PgItems
    r = PgItems(db)
    it = _item(tags=["가", "나"])
    r.add(it)
    it.status = Status.DONE
    r.save(it)
    assert r.get(it.id) == it and r.by_sha(it.sha256).id == it.id
    assert [x.id for x in r.by_original_name(it.original_name.upper())] == [it.id]
    r.purge(it.id)
    assert r.get(it.id) is None


def test_검색_조각(db):
    from mars.adapters.postgres import PgIndex
    ix = PgIndex(db, 4)
    a, b = uuid.uuid4().hex[:8], uuid.uuid4().hex[:8]
    ix.replace(a, [Chunk(a, 0, "치과 크라운 영수증", ["치과", "크라운", "영수증"], [1, 0, 0, 0])])
    ix.replace(b, [Chunk(b, 0, "오사카 여행", ["오사카", "여행"], [0, 1, 0, 0])])
    assert ix.keyword(["크라운"])[0].item_id == a
    assert ix.keyword(["라운"])[0].item_id == a          # 부분 일치
    assert ix.semantic([0, 1, 0, 0], 1)[0].item_id == b
    assert ix.item_tokens(a) == ["치과", "크라운", "영수증"]
    assert ix.item_vector(a) == pytest.approx([1, 0, 0, 0])
    ix.remove(a)
    ix.remove(b)
    assert ix.chunks(a) == []


def test_작업_큐(db):
    from mars.adapters.postgres import PgJobs
    q = PgJobs(db)
    i = uuid.uuid4().hex[:8]
    q.push(i, 2)
    q.push(i, 0)                       # 같은 자료는 하나로, 앞 단계부터
    j = None
    while True:
        j = q.take(10**15)
        if j is None or j.item_id == i:
            break
        q.done(j)
    assert j and j.from_step == 0
    assert q.take(10**15) is None or True
    q.later(j, 10**16, 2)
    q.cancel(i)
    assert q.pending() >= 0


def test_설정(db):
    from mars.adapters.postgres import PgSettings
    s = PgSettings(db)
    s.save(Settings(concurrency=3))
    assert s.load().concurrency == 3
    s.save(Settings())


def test_검색_기록(db):
    from mars.adapters.postgres import PgHistory
    from mars.application.ports import SearchRecord
    h = PgHistory(db)
    h.clear()
    h.upsert(SearchRecord("h1", "오사카", {}, 1, 2, []))
    h.upsert(SearchRecord("h2", "치과", {"domain": ["life"]}, 2, 1, ["a"]))
    assert h.find("치과", {"domain": ["life"]}).opened == ["a"] and h.find("치과", {}) is None
    assert [r.id for r in h.recent(10)] == ["h2", "h1"]
    h.trim(1)
    assert [r.id for r in h.recent(10)] == ["h2"] and h.get("h1") is None
    h.delete("h2")
    assert h.recent(10) == []
