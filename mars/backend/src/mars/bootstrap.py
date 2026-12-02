"""조립 지점(composition root): 환경 설정을 읽어 포트에 실제 구현을 주입한다. 다른 곳에서는 구현을 고르지 않는다."""
from __future__ import annotations

import os

from mars.application.context import Ports
from mars.application.ports import Settings


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def build_for_tests(clock=None, ai=None, embedder=None) -> Ports:
    from mars.adapters import memory as m
    from mars.adapters.converters import Converter
    from mars.adapters.fake_ai import FakeAi
    from mars.adapters.text import HashEmbedder, SimpleTokenizer
    return Ports(items=m.MemoryItems(), blobs=m.MemoryBlobs(), converter=Converter(fetch_url=False), ai=ai or FakeAi(),
                 embedder=embedder or HashEmbedder(), tokenizer=SimpleTokenizer(), index=m.MemoryIndex(),
                 jobs=m.MemoryJobs(), events=m.MemoryEvents(), settings=m.MemorySettings(Settings()),
                 feedback=m.MemoryFeedback(), ai_log=m.MemoryAiLog(), archive=m.ZipArchive(),
                 clock=clock or m.FixedClock(1_764_300_000_000), ids=m.SeqIds(), history=m.MemoryHistory(),
                 pdf=m.RecordingPdf())


def _ai():
    provider = _env("AI_PROVIDER", "fake")
    if provider == "claude":
        if _env("ANTHROPIC_API_KEY") or _env("ANTHROPIC_AUTH_TOKEN"):
            # 구독만 쓴다: API 키가 있으면 요금이 나올 수 있으므로 시작하지 않는다(A-01)
            raise SystemExit("ANTHROPIC_API_KEY/ANTHROPIC_AUTH_TOKEN이 설정돼 있어 시작하지 않습니다. 구독 토큰만 쓰세요.")
        token = _env("CLAUDE_CODE_OAUTH_TOKEN")
        token_file = _env("CLAUDE_TOKEN_FILE", "/run/secrets/claude_token")
        if not token and os.path.exists(token_file):
            token = open(token_file, encoding="utf-8").read().strip()
        if not token:
            raise SystemExit("Claude 구독 토큰이 없습니다. README의 ‘Claude 연결’을 따라 secrets/claude_token을 만드세요.")
        from mars.adapters.claude_ai import ClaudeSubscriptionAi
        return ClaudeSubscriptionAi(token)
    from mars.adapters.fake_ai import FakeAi
    return FakeAi()


def _text_adapters():
    from mars.adapters.text import HashEmbedder, KiwiTokenizer, SimpleTokenizer, TeiEmbedder
    try:
        tok = KiwiTokenizer()
    except Exception:
        tok = SimpleTokenizer()
    url = _env("EMBEDDER_URL")
    emb = TeiEmbedder(url) if url else HashEmbedder()
    return tok, emb


def build(role: str = "app") -> Ports:
    """STORAGE=memory면 DB 없이 한 프로세스로(시연·개발), postgres면 실제 구성."""
    from mars.adapters import memory as m
    from mars.adapters.converters import Converter
    storage = _env("STORAGE", "postgres")
    tok, emb = _text_adapters()
    ai = _ai() if role in ("worker", "all") or storage == "memory" else _app_ai()
    if storage == "memory":
        return Ports(items=m.MemoryItems(), blobs=m.MemoryBlobs(), converter=Converter(), ai=ai, embedder=emb,
                     tokenizer=tok, index=m.MemoryIndex(), jobs=m.MemoryJobs(), events=m.MemoryEvents(),
                     settings=m.MemorySettings(), feedback=m.MemoryFeedback(), ai_log=m.MemoryAiLog(),
                     archive=m.ZipArchive(), clock=m.SystemClock(), ids=m.UuidIds(), history=m.MemoryHistory(),
                     pdf=_pdf())
    from mars.adapters import postgres as pg
    from mars.adapters.fs_blobs import FileBlobs
    db = pg.Database(_env("DATABASE_URL", "postgresql://mars:mars@db:5432/mars"))
    db.migrate(emb.dim)
    return Ports(items=pg.PgItems(db), blobs=FileBlobs(_env("ORIGINALS_DIR", "/data/originals")),
                 converter=Converter(), ai=ai, embedder=emb, tokenizer=tok, index=pg.PgIndex(db, emb.dim),
                 jobs=pg.PgJobs(db), events=pg.PgEvents(db), settings=pg.PgSettings(db), feedback=pg.PgFeedback(db),
                 ai_log=pg.PgAiLog(db), archive=m.ZipArchive(), clock=m.SystemClock(), ids=m.UuidIds(),
                 history=pg.PgHistory(db), pdf=_pdf())


def _pdf():
    """번역본 PDF: 도커 이미지의 한글·일본어 글꼴로 그린다."""
    from mars.adapters.pdf import FpdfWriter
    return FpdfWriter()


def _app_ai():
    """app 컨테이너는 구독 토큰을 갖지 않는다. AI 답변은 worker에 부탁한다."""
    from mars.adapters.remote_ai import WorkerAi
    return WorkerAi(_env("WORKER_URL", "http://worker:8090"))
