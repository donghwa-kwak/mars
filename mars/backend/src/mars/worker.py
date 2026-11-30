"""worker: 작업 큐를 꺼내 정리 흐름을 돌리고, app의 AI 답변 부탁을 받는다. 구독 토큰은 여기에만 있다."""
from __future__ import annotations

import logging
import threading

from fastapi import Body   # 경로 함수의 형식 표시에 쓰므로 모듈 맨 위에서 가져온다

from mars.application.context import Ports
from mars.application.items import PurgeTrash
from mars.application.pipeline import ProcessJob

log = logging.getLogger("mars.worker")


def run_loop(p: Ports, stop: threading.Event, n: int = 0) -> None:
    while not stop.is_set():
        try:
            job = p.jobs.take(p.clock.now())
        except Exception:
            log.exception("작업 큐를 읽지 못했습니다")
            stop.wait(3)
            continue
        if not job:
            stop.wait(0.7)
            continue
        try:
            ProcessJob(p).execute(job)
        except Exception:
            log.exception("작업 %s 처리 중 오류", job.id)
            try:
                p.jobs.done(job)
            except Exception:
                pass


def housekeeping(p: Ports, stop: threading.Event) -> None:
    while not stop.wait(3600):
        try:
            n = PurgeTrash(p).execute()
            if n:
                log.info("휴지통에서 30일 지난 자료 %d개를 지웠습니다", n)
        except Exception:
            log.exception("휴지통 정리 실패")


def create_worker_app(p: Ports):
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse

    from mars.application.ports import AiLimitReached, AiUnavailable

    app = FastAPI(title="MARS worker", docs_url=None, openapi_url=None)
    stop = threading.Event()

    @app.on_event("startup")
    def _start():
        if hasattr(p.jobs, "unlock_all"):
            p.jobs.unlock_all()
        n = max(1, p.settings.load().concurrency)
        for i in range(n):
            threading.Thread(target=run_loop, args=(p, stop, i), daemon=True).start()
        threading.Thread(target=housekeeping, args=(p, stop), daemon=True).start()
        log.info("worker 시작: AI=%s, 동시 처리 %d개", p.ai.name, n)

    @app.on_event("shutdown")
    def _stop():
        stop.set()

    @app.get("/ai/name")
    def name():
        return {"name": p.ai.name}

    @app.post("/ai/answer")
    def answer(b: dict = Body(default={})):   # 일반 함수: Agent SDK가 자기 이벤트 루프를 돌릴 수 있게 스레드에서 실행
        try:
            text = p.ai.answer(b["question"], [tuple(s) for s in b["sources"]], b.get("model", "claude-sonnet-5-5"))
        except AiLimitReached as e:
            return JSONResponse({"resumeAt": e.resume_at}, 429)
        except AiUnavailable as e:
            return JSONResponse({"error": str(e)}, 503)
        return {"text": text}

    @app.post("/ai/probe")
    def probe():
        return {"ok": p.ai.probe()}

    return app
