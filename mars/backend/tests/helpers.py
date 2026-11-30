from mars.application.ingest import UploadedFile, UploadFiles
from mars.application.pipeline import ProcessJob
from mars.bootstrap import build_for_tests


def drain(p, max_jobs: int = 500) -> int:
    """작업 큐가 빌 때까지(지금 시각 기준) worker처럼 처리한다."""
    n = 0
    while n < max_jobs:
        job = p.jobs.take(p.clock.now())
        if not job:
            return n
        ProcessJob(p).execute(job)
        n += 1
    raise AssertionError("작업이 끝나지 않습니다")


def upload(p, name: str, text: str | bytes, **kw):
    data = text.encode("utf-8") if isinstance(text, str) else text
    return UploadFiles(p).execute([UploadedFile(name, data, **kw)])


def ports(**kw):
    return build_for_tests(**kw)
