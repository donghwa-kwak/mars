"""app 컨테이너용 AI 어댑터: 구독 토큰은 worker에만 있으므로, AI 답변·연결 확인은 worker에 부탁한다."""
from __future__ import annotations

import httpx

from mars.application.ports import AiLimitReached, AiUnavailable
from mars.domain.model import Analysis


class WorkerAi:
    def __init__(self, url: str):
        self._http = httpx.Client(base_url=url.rstrip("/"), timeout=200)
        self.name = "Claude 구독"
        try:
            self.name = self._http.get("/ai/name", timeout=3).json().get("name", self.name)
        except Exception:
            pass

    def _post(self, path: str, body: dict) -> dict:
        try:
            r = self._http.post(path, json=body)
        except httpx.HTTPError as e:
            raise AiUnavailable("worker에 연결하지 못했습니다") from e
        if r.status_code == 429:
            raise AiLimitReached(r.json().get("resumeAt"))
        if r.status_code >= 400:
            raise AiUnavailable(r.text[:200])
        return r.json()

    def analyze(self, title: str, text: str, images: list[bytes], model: str) -> Analysis:
        raise AiUnavailable("자료 분석은 worker가 합니다")

    def answer(self, question: str, sources: list[tuple[str, str]], model: str) -> str:
        return self._post("/ai/answer", {"question": question, "sources": sources, "model": model})["text"]

    def translate(self, text: str, source_lang: str, model: str) -> str:
        raise AiUnavailable("번역은 worker가 작업 큐에서 합니다")

    def probe(self) -> bool:
        try:
            return bool(self._post("/ai/probe", {})["ok"])
        except (AiUnavailable, AiLimitReached):
            return False
