"""화면이 쓰는 모양(프로토타입과 같은 이름)으로 바꾼다."""
from __future__ import annotations

from mars.domain.language import lang_of
from mars.domain.model import Item
from mars.domain.policies import body_of

_CAMEL = {"doc_type": "type", "summary_short": "summaryShort", "summary_long": "summaryLong", "doc_date": "docDate"}


def item_light(it: Item) -> dict:
    return {
        "id": it.id, "title": it.title, "domain": it.domain, "type": it.doc_type, "fmt": it.fmt, "size": it.size,
        "saved": it.saved_at, "docDate": it.doc_date, "tags": it.tags, "summaryShort": it.summary_short,
        "summaryLong": it.summary_long, "keyPoints": it.key_points, "confidence": it.confidence,
        "status": it.status.value, "failStage": it.fail_stage, "failPlan": it.fail_kind, "error": it.error,
        "attempts": it.attempts, "retrying": it.retrying, "recovered": it.recovered, "aiExcluded": it.ai_excluded,
        "source": it.source, "overrides": {_CAMEL.get(k, k): True for k in it.overrides}, "raw": it.original_name,
        "versionGroup": it.version_group_id, "sameNameOf": it.same_name_of, "superseded": it.superseded_by,
        "nVersions": len(it.versions), "model": it.model, "deleted": it.deleted,
        "lang": it.lang if it.lang is not None else lang_of(body_of(it)),
        "translationStatus": it.translation_status, "translationProgress": it.translation_progress,
        "translationError": it.translation_error,
    }


def item_full(it: Item) -> dict:
    d = item_light(it)
    d.update({
        "pages": it.pages, "text": it.text, "translation": it.translation, "translatedAt": it.translated_at,
        "translationModel": it.translation_model,
        "history": [{"at": h.at, "field": h.field, "before": h.before, "after": h.after} for h in it.history],
        "versions": [{"at": v.at, "text": v.text} for v in it.versions],
    })
    return d
