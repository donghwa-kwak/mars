# app·worker가 함께 쓰는 이미지. 역할은 ROLE 환경 변수로 나눈다.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=Asia/Seoul WEB_DIR=/app/web

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl tzdata \
    # 번역본 PDF용 글꼴: 한글(나눔고딕) · 일본어(IPA고딕) · 기호(DejaVu)
    fonts-nanum fonts-ipafont-gothic fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 라이브러리 먼저(코드가 바뀌어도 이 층은 다시 받지 않는다)
COPY backend/pyproject.toml backend/pyproject.toml
RUN python -c "import tomllib;d=tomllib.load(open('backend/pyproject.toml','rb'))['project']['optional-dependencies'];open('/tmp/req.txt','w').write('\n'.join(d['server']+d['dev']))" \
 && pip install -r /tmp/req.txt

COPY backend/src backend/src
COPY backend/tests backend/tests
COPY web web
COPY scripts/smoke.py scripts/smoke.py
RUN pip install --no-deps ./backend

# root가 아닌 사용자로 실행
RUN useradd -m -u 1000 mars && mkdir -p /data/originals && chown -R mars:mars /data /app
USER mars

EXPOSE 8080 8090
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD curl -fs "http://127.0.0.1:${PORT:-8080}/api/health" || curl -fs "http://127.0.0.1:8090/ai/name" || exit 1
CMD ["python", "-m", "mars.main"]
