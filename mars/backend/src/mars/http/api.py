"""HTTP API(9장)와 화면 파일. 각 경로는 유스케이스 하나를 부르고, 결과를 화면 모양으로 바꿀 뿐이다."""
from __future__ import annotations

import json
import os
import threading
from urllib.parse import quote

from fastapi import Body, FastAPI, File, Form, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from mars.application.context import Ports
from mars.application.ingest import (Conflict, DecideSensitive, EditText, Invalid, NotFound, PasteContent, ReplaceFile,
                                     ResolveSameName, SaveNote, UploadedFile, UploadFiles)
from mars.application.history import (ClearSearches, DeleteSearch, ListSearches, RecordOpened,
                                      RecordSearch)
from mars.application.items import (BulkCategory, DownloadOriginals, GetItem, ListItems, Overview, RestoreItems,
                                    SaveSettings, TrashItems, UpdateItemInfo, settings_dict)
from mars.application.pipeline import ProbeAi, Reanalyze, RetryFailed, RetryItem
from mars.application.translate import (CancelTranslation, DownloadTranslation, EstimateTranslation,
                                        RequestTranslation)
from mars.application.search import (AnswerQuestion, DismissRecommendation, Filters, Recommend, RelatedOf,
                                     SearchItems)

from .serialize import item_full, item_light

WEB_DIR = os.environ.get("WEB_DIR", os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "web"))


def create_app(p: Ports) -> FastAPI:
    app = FastAPI(title="MARS", docs_url="/api/docs", openapi_url="/api/openapi.json")

    @app.exception_handler(NotFound)
    async def _nf(_, e):
        return JSONResponse({"error": "자료를 찾을 수 없어요"}, 404)

    @app.exception_handler(Invalid)
    async def _bad(_, e):
        return JSONResponse({"error": str(e)}, 400)

    @app.exception_handler(Conflict)
    async def _conflict(_, e):
        return JSONResponse({"error": str(e)}, 409)

    # ---------- 자료 ----------
    @app.get("/api/items")
    def list_items():
        return [item_light(i) for i in ListItems(p).execute()]

    @app.get("/api/items/{item_id}")
    def get_item(item_id: str):
        return item_full(GetItem(p).execute(item_id))

    @app.post("/api/items")
    def upload(files: list[UploadFile] = File(...), paths: str = Form("")):
        rel = json.loads(paths) if paths else []
        batch = []
        for i, f in enumerate(files):
            batch.append(UploadedFile(fix_name(f.filename or "file"), f.file.read(), f.content_type or "",
                                      rel[i] if i < len(rel) else ""))
        r = UploadFiles(p).execute(batch)
        return {"created": r.created, "duplicates": r.duplicates, "rejected": r.rejected, "sameName": r.same_name}

    @app.post("/api/items/paste")
    def paste(b: dict = Body(default={})):
        return item_light(PasteContent(p).execute(b.get("text", "")))

    @app.post("/api/notes")
    def new_note(b: dict = Body(default={})):
        return item_light(SaveNote(p).execute(b.get("title", ""), b.get("text", ""), bool(b.get("aiExcluded"))))

    @app.put("/api/items/{item_id}/text")
    def edit_text(item_id: str, b: dict = Body(default={})):
        return item_full(EditText(p).execute(item_id, b.get("title"), b.get("text", ""), int(b.get("base", 0))))

    @app.patch("/api/items/{item_id}")
    def update_info(item_id: str, b: dict = Body(default={})):
        names = {"title": "title", "domain": "domain", "type": "doc_type", "tags": "tags", "docDate": "doc_date",
                 "summaryShort": "summary_short", "aiExcluded": "ai_excluded"}
        return item_full(UpdateItemInfo(p).execute(item_id, {names[k]: v for k, v in b.items() if k in names}))

    @app.post("/api/items/{item_id}/same-name")
    def same_name(item_id: str, b: dict = Body(default={})):
        it = ResolveSameName(p).execute(item_id, b.get("choice", ""))
        return {"item": item_light(it) if it else None}

    @app.post("/api/items/{item_id}/retry")
    def retry(item_id: str):
        return item_light(RetryItem(p).execute(item_id))

    @app.post("/api/items/retry-failed")
    def retry_failed():
        return {"count": RetryFailed(p).execute()}

    @app.post("/api/items/{item_id}/replace")
    def replace(item_id: str, file: UploadFile = File(...)):
        f = UploadedFile(fix_name(file.filename or "file"), file.file.read(), file.content_type or "")
        return item_light(ReplaceFile(p).execute(item_id, f))

    @app.post("/api/items/{item_id}/sensitive")
    def sensitive(item_id: str, b: dict = Body(default={})):
        return item_light(DecideSensitive(p).execute(item_id, bool(b.get("exclude"))))

    @app.post("/api/items/bulk")
    def bulk(b: dict = Body(default={})):
        ids, action = list(b.get("ids", [])), b.get("action")
        if action == "trash":
            return {"count": TrashItems(p).execute(ids)}
        if action == "restore":
            return {"count": RestoreItems(p).execute(ids)}
        if action == "domain":
            return {"count": BulkCategory(p).execute(ids, b.get("domain", ""))}
        if action == "reanalyze":
            return {"count": Reanalyze(p).execute(ids)}
        raise Invalid("알 수 없는 처리")

    # ---------- 번역(원할 때만) ----------
    @app.get("/api/items/{item_id}/translation/estimate")
    def translation_estimate(item_id: str):
        return EstimateTranslation(p).execute(item_id)

    @app.post("/api/items/{item_id}/translate")
    def translate(item_id: str):
        return item_light(RequestTranslation(p).execute(item_id))

    @app.delete("/api/items/{item_id}/translation")
    def cancel_translation(item_id: str):
        return item_light(CancelTranslation(p).execute(item_id))

    @app.get("/api/items/{item_id}/translation/download")
    def download_translation(item_id: str, fmt: str = "txt"):
        d = DownloadTranslation(p).execute(item_id, fmt)
        return Response(d.data, media_type=d.media_type,
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(d.filename)}"})

    @app.get("/api/items/{item_id}/related")
    def related(item_id: str):
        return [{"item": item_light(i), "why": why} for i, why in RelatedOf(p).execute(item_id)]

    @app.get("/api/items/{item_id}/original")
    def original(item_id: str, inline: int = 0):
        d = DownloadOriginals(p).execute([item_id])
        disp = "inline" if inline else "attachment"
        return Response(d.data, media_type=_guess(d.filename) if inline else d.media_type,
                        headers={"Content-Disposition": f"{disp}; filename*=UTF-8''{quote(d.filename)}"})

    @app.get("/api/originals")
    def originals(ids: str):
        d = DownloadOriginals(p).execute([i for i in ids.split(",") if i])
        return Response(d.data, media_type=d.media_type,
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(d.filename)}"})

    # ---------- 검색 ----------
    @app.get("/api/search")
    def search(q: str = "", domains: str = "", type: str = "", fmt: str = "", period: int = 0, record: int = 0):
        f = Filters([d for d in domains.split(",") if d], type, fmt, period)
        pq, res = SearchItems(p).execute(q, f)
        rec = RecordSearch(p).execute(q, {"domain": f.domains, "type": type, "fmt": fmt, "period": period},
                                      len(res)) if record else None
        return {"understood": pq.understood(), "terms": pq.terms, "historyId": rec.id if rec else None,
                "results": [{"id": r.item.id, "score": r.score, "sem": r.sem, "terms": r.terms,
                             "snippet": r.snippet, "loc": r.loc} for r in res]}

    # ---------- 최근 검색 기록 ----------
    @app.get("/api/searches")
    def searches(limit: int = 10):
        return [{"id": r.id, "q": r.query, "filters": r.filters, "at": r.at, "count": r.count,
                 "opened": [{"id": i.id, "title": i.title, "domain": i.domain, "fmt": i.fmt} for i in items]}
                for r, items in ListSearches(p).execute(limit)]

    @app.post("/api/searches/{record_id}/opened")
    def search_opened(record_id: str, b: dict = Body(default={})):
        RecordOpened(p).execute(record_id, str(b.get("itemId", "")))
        return {"ok": True}

    @app.delete("/api/searches/{record_id}")
    def delete_search(record_id: str):
        DeleteSearch(p).execute(record_id)
        return {"ok": True}

    @app.delete("/api/searches")
    def clear_searches():
        ClearSearches(p).execute()
        return {"ok": True}

    @app.post("/api/recommend")
    def recommend(b: dict = Body(default={})):
        recs = Recommend(p).execute(b.get("q", ""), b.get("resultIds", []), b.get("opened", []), b.get("scores"))
        return [{"id": r.item.id, "pct": r.pct, "words": r.words, "inTitle": r.in_title, "anchorId": r.anchor.id,
                 "anchorTitle": r.anchor.title, "fromOpened": r.from_opened, "line": r.line,
                 "inResults": r.in_results, "semantic": r.semantic} for r in recs]

    @app.post("/api/recommend/dismiss")
    def dismiss(b: dict = Body(default={})):
        DismissRecommendation(p).execute(b.get("q", ""), b.get("id", ""), bool(b.get("undo")))
        return {"ok": True}

    @app.post("/api/answer")
    def answer(b: dict = Body(default={})):
        q = b.get("q", "")
        _, res = SearchItems(p).execute(q, Filters())
        a = AnswerQuestion(p).execute(q, res)
        return {"byAi": a.by_ai, "note": a.note,
                "sentences": [{"text": t, "cite": k} for t, k in a.sentences],
                "sources": [{"id": it.id, "title": it.title, "loc": loc} for it, loc in a.sources]}

    # ---------- 진행 상황·설정 ----------
    @app.get("/api/overview")
    def overview():
        return Overview(p).execute()

    @app.get("/api/settings")
    def get_settings():
        return settings_dict(p.settings.load())

    @app.put("/api/settings")
    def put_settings(b: dict = Body(default={})):
        return settings_dict(SaveSettings(p).execute(b))

    @app.post("/api/ai/probe")
    def probe():
        return {"ok": ProbeAi(p).execute()}

    @app.get("/api/health")
    def health():
        return {"ok": True}

    # ---------- 실시간(SSE) ----------
    @app.get("/api/events")
    def events():
        def gen():
            yield "retry: 3000\n\n"
            for ev in p.events.subscribe():
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # ---------- 화면 ----------
    web = os.path.abspath(WEB_DIR)
    if os.path.isdir(web):
        @app.get("/")
        def index():
            return FileResponse(os.path.join(web, "index.html"), headers={"Cache-Control": "no-cache"})
        app.mount("/", StaticFiles(directory=web), name="web")
    return app


def fix_name(name: str) -> str:
    """윈도 도구가 보낸 파일 이름이 latin-1로 잘못 풀린 경우(UTF-8·CP949 바이트) 되살린다."""
    try:
        raw = name.encode("latin-1")
    except UnicodeEncodeError:
        return name          # 이미 제대로 풀린 이름
    for enc in ("utf-8", "cp949"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return name


def _guess(name: str) -> str:
    import mimetypes
    return mimetypes.guess_type(name)[0] or "application/octet-stream"


def start_workers(p: Ports, stop: threading.Event) -> list[threading.Thread]:
    """같은 프로세스 안에서 작업 큐를 처리(STORAGE=memory 시연용·worker 컨테이너)."""
    from mars.worker import run_loop
    n = max(1, p.settings.load().concurrency)
    threads = [threading.Thread(target=run_loop, args=(p, stop, i), daemon=True, name=f"job-{i}") for i in range(n)]
    for t in threads:
        t.start()
    return threads
