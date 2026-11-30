"""실행 진입점. ROLE=app | worker | all(DB 없이 한 프로세스로 시연)."""
from __future__ import annotations

import logging
import os
import threading

import uvicorn

from mars.bootstrap import build


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    role = os.environ.get("ROLE", "app")
    port = int(os.environ.get("PORT", "8090" if role == "worker" else "8080"))
    host = os.environ.get("HOST", "0.0.0.0")
    if role == "worker":
        from mars.worker import create_worker_app
        app = create_worker_app(build("worker"))
    else:
        from mars.http.api import create_app, start_workers
        p = build("all" if role == "all" else "app")
        app = create_app(p)
        if role == "all":
            start_workers(p, threading.Event())
    uvicorn.run(app, host=host, port=port, log_level="info", timeout_keep_alive=30)


if __name__ == "__main__":
    main()
