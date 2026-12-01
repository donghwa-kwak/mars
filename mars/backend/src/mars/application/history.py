"""최근 검색 기록(FR-SRC-17·18): 검색어·필터와 그 검색에서 열어 본 자료를 남겨, 실수로 닫아도 바로 다시 꺼낸다."""
from __future__ import annotations

import json
import re

from mars.domain.model import Item

from .context import Ports
from .ports import SearchRecord

MAX_RECORDS = 30      # 최근 검색은 30개까지
MAX_OPENED = 5        # 검색마다 열어 본 자료는 최근 5개까지


def _norm_query(q: str) -> str:
    return re.sub(r"\s+", " ", (q or "").strip())[:200]


def _norm_filters(f: dict | None) -> dict:
    """빈 값은 빼고 키 순서를 고정해 같은 조건이면 같은 기록이 되게 한다."""
    out = {}
    for k, v in sorted((f or {}).items()):
        if isinstance(v, list):
            v = sorted(str(x) for x in v if x)
        if v in (None, "", [], 0, "0"):
            continue
        out[k] = v
    return json.loads(json.dumps(out, sort_keys=True))


class RecordSearch:
    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, query: str, filters: dict | None, count: int) -> SearchRecord | None:
        q = _norm_query(query)
        if not q or not self.p.settings.load().save_search_history:
            return None
        f = _norm_filters(filters)
        now = self.p.clock.now()
        rec = self.p.history.find(q, f)
        if rec:
            rec.at, rec.count = now, count
        else:
            rec = SearchRecord(self.p.ids.new_id(), q, f, now, count, [])
        self.p.history.upsert(rec)
        self.p.history.trim(MAX_RECORDS)
        return rec


class RecordOpened:
    """검색 결과·연관 자료·AI 답변 출처에서 자료를 열면 그 검색 기록에 더한다."""

    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, record_id: str, item_id: str) -> None:
        rec = self.p.history.get(record_id)
        if not rec or not self.p.items.get(item_id):
            return
        rec.opened = ([item_id] + [i for i in rec.opened if i != item_id])[:MAX_OPENED]
        self.p.history.upsert(rec)


class ListSearches:
    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, limit: int = 10) -> list[tuple[SearchRecord, list[Item]]]:
        out = []
        for rec in self.p.history.recent(limit):
            items = [self.p.items.get(i) for i in rec.opened]
            out.append((rec, [i for i in items if i and not i.deleted and i.superseded_by is None]))
        return out


class DeleteSearch:
    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self, record_id: str) -> None:
        self.p.history.delete(record_id)


class ClearSearches:
    def __init__(self, ports: Ports):
        self.p = ports

    def execute(self) -> None:
        self.p.history.clear()
