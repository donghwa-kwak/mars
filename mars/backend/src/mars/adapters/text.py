"""형태소 분석·임베딩 어댑터: Kiwi와 bge-m3(TEI), 그리고 라이브러리가 없을 때 쓰는 간단한 대체품."""
from __future__ import annotations

import hashlib
import math
import re

from mars.domain.query import strip_josa

_SPLIT = re.compile(r"[\s·,.()\[\]:;\"'“”‘’/~\-–—!?#*>|<=+_{}…]+")


class SimpleTokenizer:
    """공백으로 나누고 조사를 뗀다(프로토타입 방식). Kiwi가 없을 때 대체."""

    def nouns(self, text: str) -> list[str]:
        out = []
        for w in _SPLIT.split(text or ""):
            if not w:
                continue
            b = strip_josa(w)
            if len(b) >= 2 and not re.fullmatch(r"[\d,.%]+", b):
                out.append(b)
        return out


class KiwiTokenizer:
    """Kiwi 형태소 분석: 명사·외래어·영문·숫자+단위를 남긴다."""

    KEEP = {"NNG", "NNP", "NNB", "SL", "SH", "XR"}

    def __init__(self) -> None:
        from kiwipiepy import Kiwi  # 무거운 라이브러리는 어댑터 안에서만
        self._kiwi = Kiwi()
        self._fallback = SimpleTokenizer()

    def nouns(self, text: str) -> list[str]:
        if not text:
            return []
        out: list[str] = []
        prev_noun, prev_end = "", -1
        for tok in self._kiwi.tokenize(text[:20000]):
            if tok.tag in self.KEEP:
                form = tok.form
                # 띄어쓰기 없이 붙은 명사(고객+사)만 합친 말도 함께 넣는다
                if prev_noun and tok.tag.startswith("NN") and tok.start == prev_end:
                    out.append(prev_noun + form)
                if len(form) >= 2 or tok.tag in ("SL", "SH"):
                    out.append(form)
                prev_noun = form if tok.tag.startswith("NN") else ""
                prev_end = tok.start + tok.len
            else:
                prev_noun, prev_end = "", -1
        # 원래 띄어쓰기 단위 말(조사 뗀)도 함께: ‘확정일자’ 같은 복합어 검색이 쉬워진다
        out.extend(self._fallback.nouns(text))
        return [w for w in out if len(w) >= 2]


class HashEmbedder:
    """의미를 모르는 대체 임베딩(단어 해시). 의미 검색은 꺼진다(meaningful=False)."""

    meaningful = False

    def __init__(self, dim: int = 256) -> None:
        self.dim = dim
        self._tok = SimpleTokenizer()

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for t in texts:
            v = [0.0] * self.dim
            for w in self._tok.nouns(t):
                h = int(hashlib.md5(w.encode()).hexdigest(), 16)
                v[h % self.dim] += 1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


class TeiEmbedder:
    """HuggingFace text-embeddings-inference 컨테이너(bge-m3, 1024차원)."""

    meaningful = True
    dim = 1024

    def __init__(self, url: str, timeout: float = 120.0) -> None:
        import httpx
        self._http = httpx.Client(base_url=url.rstrip("/"), timeout=timeout)

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), 8):            # embedder의 --max-client-batch-size와 맞춘다
            batch = [t[:4000] or " " for t in texts[i:i + 8]]
            r = self._http.post("/embed", json={"inputs": batch, "normalize": True, "truncate": True})
            r.raise_for_status()
            out.extend(r.json())
        return out
