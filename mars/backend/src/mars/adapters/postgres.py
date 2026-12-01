"""PostgreSQL 16 + pgvector 어댑터: 자료, 검색 조각(형태소 tsvector·부분 일치·벡터), 작업 큐(SKIP LOCKED), LISTEN/NOTIFY."""
from __future__ import annotations

import json
import time
from dataclasses import asdict
from typing import Iterator

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import tuple_row
from psycopg_pool import ConnectionPool

from mars.application.ports import AiCall, Chunk, Hit, Job, SearchRecord, Settings
from mars.domain.model import Item

CHANNEL = "mars_events"


class Database:
    def __init__(self, url: str):
        self.url = url
        self._wait_ready()
        with psycopg.connect(url, autocommit=True) as c:
            c.execute("CREATE EXTENSION IF NOT EXISTS vector")
            c.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        self.pool = ConnectionPool(url, min_size=1, max_size=8, kwargs={"autocommit": True},
                                   configure=register_vector, open=True)

    def _wait_ready(self, seconds: int = 60) -> None:
        end = time.time() + seconds
        while True:
            try:
                psycopg.connect(self.url, connect_timeout=3).close()
                return
            except psycopg.OperationalError:
                if time.time() > end:
                    raise
                time.sleep(1)

    def migrate(self, dim: int = 1024) -> None:
        with self.pool.connection() as c:
            c.execute("SELECT pg_advisory_lock(4242)")
            try:
                c.execute("""
                CREATE TABLE IF NOT EXISTS meta(key text PRIMARY KEY, value text NOT NULL);
                CREATE TABLE IF NOT EXISTS items(
                  id text PRIMARY KEY, data jsonb NOT NULL, status text NOT NULL, sha256 text NOT NULL DEFAULT '',
                  original_name text NOT NULL DEFAULT '', saved_at bigint NOT NULL, deleted_at bigint);
                CREATE INDEX IF NOT EXISTS items_sha ON items(sha256);
                CREATE INDEX IF NOT EXISTS items_name ON items(lower(original_name));
                CREATE INDEX IF NOT EXISTS items_saved ON items(saved_at DESC);
                CREATE TABLE IF NOT EXISTS jobs(
                  id bigserial PRIMARY KEY, item_id text NOT NULL, from_step int NOT NULL, run_after bigint NOT NULL DEFAULT 0,
                  attempts int NOT NULL DEFAULT 0, locked_at bigint, created_at bigint NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS jobs_ready ON jobs(run_after) WHERE locked_at IS NULL;
                CREATE TABLE IF NOT EXISTS settings(id int PRIMARY KEY DEFAULT 1, data jsonb NOT NULL);
                CREATE TABLE IF NOT EXISTS related_feedback(key text NOT NULL, item_id text NOT NULL, PRIMARY KEY(key, item_id));
                CREATE TABLE IF NOT EXISTS ai_calls(id bigserial PRIMARY KEY, at bigint NOT NULL, task text, model text,
                  ms int, ok boolean, note text);
                CREATE INDEX IF NOT EXISTS ai_calls_at ON ai_calls(at);
                CREATE TABLE IF NOT EXISTS search_history(
                  id text PRIMARY KEY, query text NOT NULL, filters jsonb NOT NULL DEFAULT '{}'::jsonb,
                  at bigint NOT NULL, count int NOT NULL DEFAULT 0, opened jsonb NOT NULL DEFAULT '[]'::jsonb);
                CREATE INDEX IF NOT EXISTS search_history_at ON search_history(at DESC);
                """)
                row = c.execute("SELECT value FROM meta WHERE key='vector_dim'").fetchone()
                if row is None or int(row[0]) != dim:
                    # 임베딩 모델(차원)이 바뀌면 검색 조각을 새로 만들고 모두 ‘검색 준비’부터 다시
                    c.execute("DROP TABLE IF EXISTS chunks")
                    c.execute(f"""
                    CREATE TABLE chunks(
                      item_id text NOT NULL, ord int NOT NULL, text text NOT NULL, tokens text NOT NULL,
                      tsv tsvector GENERATED ALWAYS AS (to_tsvector('simple', tokens)) STORED,
                      embedding vector({int(dim)}), PRIMARY KEY(item_id, ord));
                    CREATE INDEX chunks_tsv ON chunks USING gin(tsv);
                    CREATE INDEX chunks_trgm ON chunks USING gin(text gin_trgm_ops);
                    CREATE INDEX chunks_vec ON chunks USING hnsw(embedding vector_cosine_ops);
                    """)
                    c.execute("INSERT INTO meta VALUES('vector_dim', %s) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                              (str(dim),))
                    if row is not None:
                        # 8 = 색인만 다시 만들기(AI 재분석 없음)
                        c.execute("""INSERT INTO jobs(item_id, from_step) SELECT id, 8 FROM items
                                     WHERE deleted_at IS NULL AND status IN ('done','waitai')""")
            finally:
                c.execute("SELECT pg_advisory_unlock(4242)")


class PgItems:
    def __init__(self, db: Database):
        self.db = db

    def _row(self, it: Item):
        return (it.id, json.dumps(it.to_dict(), ensure_ascii=False), it.status.value, it.sha256, it.original_name,
                it.saved_at, it.deleted_at)

    def add(self, item: Item) -> None:
        with self.db.pool.connection() as c:
            c.execute("INSERT INTO items VALUES(%s,%s,%s,%s,%s,%s,%s)", self._row(item))

    def save(self, item: Item) -> None:
        with self.db.pool.connection() as c:
            c.execute("""INSERT INTO items VALUES(%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(id) DO UPDATE SET
                         data=excluded.data, status=excluded.status, sha256=excluded.sha256,
                         original_name=excluded.original_name, saved_at=excluded.saved_at, deleted_at=excluded.deleted_at""",
                      self._row(item))

    def _many(self, sql: str, args=()) -> list[Item]:
        with self.db.pool.connection() as c:
            return [Item.from_dict(r[0]) for r in c.execute(sql, args).fetchall()]

    def get(self, item_id: str) -> Item | None:
        r = self._many("SELECT data FROM items WHERE id=%s", (item_id,))
        return r[0] if r else None

    def all(self, include_deleted: bool = False) -> list[Item]:
        return self._many("SELECT data FROM items" + ("" if include_deleted else " WHERE deleted_at IS NULL"))

    def by_sha(self, sha256: str) -> Item | None:
        r = self._many("SELECT data FROM items WHERE sha256=%s AND deleted_at IS NULL LIMIT 1", (sha256,))
        return r[0] if r else None

    def by_original_name(self, name: str) -> list[Item]:
        return self._many("SELECT data FROM items WHERE lower(original_name)=lower(%s)", (name,))

    def purge(self, item_id: str) -> None:
        with self.db.pool.connection() as c:
            c.execute("DELETE FROM items WHERE id=%s", (item_id,))


def _tsquery(terms: list[str]) -> str:
    parts = []
    for t in terms:
        toks = [w for w in t.lower().split() if w]
        if toks:
            parts.append("(" + " & ".join("'" + w.replace("\\", "\\\\").replace("'", "''") + "'" for w in toks) + ")")
    return " | ".join(parts)


def _like(t: str) -> str:
    return "%" + t.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


class PgIndex:
    def __init__(self, db: Database, dim: int):
        self.db = db
        self.dim = dim

    def replace(self, item_id: str, chunks: list[Chunk]) -> None:
        with self.db.pool.connection() as c, c.transaction():
            c.execute("DELETE FROM chunks WHERE item_id=%s", (item_id,))
            with c.cursor() as cur:
                cur.executemany("INSERT INTO chunks(item_id, ord, text, tokens, embedding) VALUES(%s,%s,%s,%s,%s)",
                                [(ch.item_id, ch.ord, ch.text, " ".join(ch.tokens),
                                  _vec(ch.vector) if ch.vector else None) for ch in chunks])

    def remove(self, item_id: str) -> None:
        with self.db.pool.connection() as c:
            c.execute("DELETE FROM chunks WHERE item_id=%s", (item_id,))

    def keyword(self, terms: list[str], limit: int = 50) -> list[Hit]:
        terms = [t for t in terms if t.strip()]
        if not terms:
            return []
        q = _tsquery(terms)
        likes = [_like(t) for t in terms]
        with self.db.pool.connection() as c:
            rows = c.execute("""
              SELECT item_id, ord,
                ((CASE WHEN %(q)s <> '' THEN ts_rank(tsv, to_tsquery('simple', %(q)s)) * 10 ELSE 0 END)
                 + (SELECT count(*) FROM unnest(%(likes)s::text[]) p WHERE c.text ILIKE p) * 0.5)
                 * (CASE WHEN ord = 0 THEN 1.5 ELSE 1 END) AS score
              FROM chunks c
              WHERE (%(q)s <> '' AND tsv @@ to_tsquery('simple', %(q)s)) OR c.text ILIKE ANY(%(likes)s::text[])
              ORDER BY score DESC LIMIT %(n)s""", {"q": q, "likes": likes, "n": limit}).fetchall()
        return [Hit(r[0], float(r[2]), r[1]) for r in rows]

    def semantic(self, vector: list[float], limit: int = 50) -> list[Hit]:
        v = _vec(vector)
        with self.db.pool.connection() as c:
            rows = c.execute("""SELECT item_id, ord, 1 - (embedding <=> %s) FROM chunks WHERE embedding IS NOT NULL
                                ORDER BY embedding <=> %s LIMIT %s""", (v, v, limit)).fetchall()
        return [Hit(r[0], float(r[2]), r[1]) for r in rows]

    def chunks(self, item_id: str) -> list[Chunk]:
        with self.db.pool.connection() as c:
            rows = c.execute("SELECT ord, text, tokens FROM chunks WHERE item_id=%s ORDER BY ord", (item_id,)).fetchall()
        return [Chunk(item_id, r[0], r[1], r[2].split()) for r in rows]

    def item_vector(self, item_id: str) -> list[float] | None:
        """자료를 대표하는 벡터: 제목·태그·AI 요약을 담은 0번 조각(없으면 조각 평균).
        긴 문서의 모든 조각을 평균하면 ‘일반적인 문서’ 방향으로 쏠려 관계없는 긴 문서끼리 0.7 넘게 비슷해졌다."""
        with self.db.pool.connection() as c:
            r = c.execute("SELECT embedding FROM chunks WHERE item_id=%s AND ord=0 AND embedding IS NOT NULL",
                          (item_id,)).fetchone()
            if not r:
                r = c.execute("SELECT avg(embedding) FROM chunks WHERE item_id=%s AND embedding IS NOT NULL",
                              (item_id,)).fetchone()
        if not r or r[0] is None:
            return None
        v = r[0]
        v = v.to_list() if hasattr(v, "to_list") else list(v)   # avg()는 pgvector Vector 객체로 온다
        return [float(x) for x in v]

    def item_tokens(self, item_id: str) -> list[str]:
        with self.db.pool.connection() as c:
            rows = c.execute("SELECT tokens FROM chunks WHERE item_id=%s", (item_id,)).fetchall()
        return [t for r in rows for t in r[0].split()]


def _vec(v):
    import numpy as np
    return np.asarray(v, dtype=np.float32)


class PgJobs:
    def __init__(self, db: Database):
        self.db = db

    def push(self, item_id: str, from_step: int, run_after: int = 0) -> None:
        with self.db.pool.connection() as c, c.transaction():
            r = c.execute("""UPDATE jobs SET from_step=LEAST(from_step,%s), run_after=LEAST(run_after,%s)
                             WHERE item_id=%s AND locked_at IS NULL RETURNING id""", (from_step, run_after, item_id)).fetchone()
            if not r:
                c.execute("INSERT INTO jobs(item_id, from_step, run_after, created_at) VALUES(%s,%s,%s,%s)",
                          (item_id, from_step, run_after, int(time.time() * 1000)))
            c.execute("SELECT pg_notify('mars_jobs', %s)", (item_id,))

    def take(self, now: int) -> Job | None:
        with self.db.pool.connection() as c:
            r = c.execute("""UPDATE jobs SET locked_at=%s, attempts=attempts+1 WHERE id = (
                               SELECT id FROM jobs WHERE locked_at IS NULL AND run_after <= %s
                               ORDER BY run_after, id FOR UPDATE SKIP LOCKED LIMIT 1)
                             RETURNING id, item_id, from_step, attempts""", (now, now)).fetchone()
        return Job(r[0], r[1], r[2], r[3]) if r else None

    def done(self, job: Job) -> None:
        with self.db.pool.connection() as c:
            c.execute("DELETE FROM jobs WHERE id=%s", (job.id,))

    def later(self, job: Job, run_after: int, from_step: int | None = None) -> None:
        with self.db.pool.connection() as c:
            c.execute("UPDATE jobs SET locked_at=NULL, run_after=%s, from_step=COALESCE(%s, from_step) WHERE id=%s",
                      (run_after, from_step, job.id))

    def pending(self) -> int:
        with self.db.pool.connection() as c:
            return c.execute("SELECT count(*) FROM jobs").fetchone()[0]

    def cancel(self, item_id: str) -> None:
        with self.db.pool.connection() as c:
            c.execute("DELETE FROM jobs WHERE item_id=%s AND locked_at IS NULL", (item_id,))

    def unlock_all(self) -> None:
        """worker가 다시 켜지면 끝나지 못한 작업을 되살린다."""
        with self.db.pool.connection() as c:
            c.execute("UPDATE jobs SET locked_at=NULL WHERE locked_at IS NOT NULL")

    def next_run_after(self) -> int | None:
        with self.db.pool.connection() as c:
            r = c.execute("SELECT min(run_after) FROM jobs WHERE locked_at IS NULL").fetchone()
        return r[0] if r else None


class PgEvents:
    def __init__(self, db: Database):
        self.db = db

    def publish(self, kind: str, data: dict) -> None:
        payload = json.dumps({"kind": kind, **data}, ensure_ascii=False)
        with self.db.pool.connection() as c:
            c.execute("SELECT pg_notify(%s, %s)", (CHANNEL, payload[:7900]))

    def subscribe(self) -> Iterator[dict]:
        conn = psycopg.connect(self.db.url, autocommit=True)
        try:
            conn.execute(f"LISTEN {CHANNEL}")
            while True:
                got = False
                for n in conn.notifies(timeout=15, stop_after=1):
                    got = True
                    try:
                        yield json.loads(n.payload)
                    except ValueError:
                        continue
                if not got:
                    yield {"kind": "ping"}
        finally:
            conn.close()


class PgSettings:
    def __init__(self, db: Database):
        self.db = db

    def load(self) -> Settings:
        with self.db.pool.connection() as c:
            r = c.execute("SELECT data FROM settings WHERE id=1").fetchone()
        if not r:
            return Settings()
        known = Settings.__dataclass_fields__.keys()
        return Settings(**{k: v for k, v in r[0].items() if k in known})

    def save(self, s: Settings) -> None:
        with self.db.pool.connection() as c:
            c.execute("INSERT INTO settings VALUES(1, %s) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                      (json.dumps(asdict(s)),))


class PgFeedback:
    def __init__(self, db: Database):
        self.db = db

    def dismiss(self, key: str, item_id: str) -> None:
        with self.db.pool.connection() as c:
            c.execute("INSERT INTO related_feedback VALUES(%s,%s) ON CONFLICT DO NOTHING", (key, item_id))

    def undismiss(self, key: str, item_id: str) -> None:
        with self.db.pool.connection() as c:
            c.execute("DELETE FROM related_feedback WHERE key=%s AND item_id=%s", (key, item_id))

    def dismissed(self, key: str) -> set[str]:
        with self.db.pool.connection() as c:
            return {r[0] for r in c.execute("SELECT item_id FROM related_feedback WHERE key=%s", (key,)).fetchall()}


class PgAiLog:
    def __init__(self, db: Database):
        self.db = db

    def add(self, call: AiCall) -> None:
        with self.db.pool.connection() as c:
            c.execute("INSERT INTO ai_calls(at, task, model, ms, ok, note) VALUES(%s,%s,%s,%s,%s,%s)",
                      (call.at, call.task, call.model, call.ms, call.ok, call.note))

    def since(self, at: int) -> list[AiCall]:
        with self.db.pool.connection() as c:
            rows = c.execute("SELECT at, task, model, ms, ok, note FROM ai_calls WHERE at >= %s ORDER BY at", (at,)).fetchall()
        return [AiCall(*r) for r in rows]


class PgHistory:
    def __init__(self, db: Database):
        self.db = db

    @staticmethod
    def _rec(r) -> SearchRecord:
        return SearchRecord(r[0], r[1], r[2], r[3], r[4], list(r[5]))

    def _one(self, sql: str, args) -> SearchRecord | None:
        with self.db.pool.connection() as c:
            r = c.execute(sql, args).fetchone()
        return self._rec(r) if r else None

    def find(self, query: str, filters: dict) -> SearchRecord | None:
        return self._one("SELECT id, query, filters, at, count, opened FROM search_history "
                         "WHERE query=%s AND filters=%s::jsonb", (query, json.dumps(filters, ensure_ascii=False)))

    def get(self, record_id: str) -> SearchRecord | None:
        return self._one("SELECT id, query, filters, at, count, opened FROM search_history WHERE id=%s", (record_id,))

    def upsert(self, rec: SearchRecord) -> None:
        with self.db.pool.connection() as c:
            c.execute("""INSERT INTO search_history VALUES(%s,%s,%s::jsonb,%s,%s,%s::jsonb) ON CONFLICT(id) DO UPDATE SET
                         query=excluded.query, filters=excluded.filters, at=excluded.at, count=excluded.count,
                         opened=excluded.opened""",
                      (rec.id, rec.query, json.dumps(rec.filters, ensure_ascii=False), rec.at, rec.count,
                       json.dumps(rec.opened)))

    def recent(self, limit: int) -> list[SearchRecord]:
        with self.db.pool.connection() as c:
            rows = c.execute("SELECT id, query, filters, at, count, opened FROM search_history "
                             "ORDER BY at DESC LIMIT %s", (limit,)).fetchall()
        return [self._rec(r) for r in rows]

    def trim(self, keep: int) -> None:
        with self.db.pool.connection() as c:
            c.execute("""DELETE FROM search_history WHERE id NOT IN
                         (SELECT id FROM search_history ORDER BY at DESC LIMIT %s)""", (keep,))

    def delete(self, record_id: str) -> None:
        with self.db.pool.connection() as c:
            c.execute("DELETE FROM search_history WHERE id=%s", (record_id,))

    def clear(self) -> None:
        with self.db.pool.connection() as c:
            c.execute("DELETE FROM search_history")
