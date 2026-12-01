# MARS: 생성형 AI 기반 개인 자료 자동 분류·검색 시스템

**MARS**(My AI Retrieval & Sorting System)는 내 PC에서만 도는 개인 자료 검색엔진입니다.
파일을 아무거나 끌어다 놓으면 AI가 읽고 분류·요약해 두고, 나중에 기억나는 대로 물어보면 원문과 요약을 찾아 줍니다.

- 기준 문서: SRS·PRD, 설계서, HTML 프로토타입 v14 (claude.ai에 게시)
- AI: 내 **Claude 구독(Pro)** 으로만 분석합니다. API 키를 쓰지 않아 별도 요금이 나오지 않습니다.
- 실행: Docker 컨테이너 4개(app · worker · db · embedder), `127.0.0.1`에서만 열립니다.

## 빠르게 실행하기

```powershell
cd mars
copy .env.example .env     # 처음 한 번. AI_PROVIDER=fake면 구독 없이 시험할 수 있어요
docker compose up -d --build
```

브라우저에서 <http://127.0.0.1:8080> 을 엽니다.

- `.env`에서 `COMPOSE_PROFILES=semantic`이면 의미 검색 모델(bge-m3, 약 2.3GB)을 처음 한 번 내려받습니다.
  모델은 Docker 메모리를 약 5GB 씁니다. 빠르게 시험만 하거나 메모리가 부족하면 `COMPOSE_PROFILES=`와 `EMBEDDER_URL=`를 비우세요.
  키워드 검색만으로도 동작합니다(의미 모델을 켜고 끄면 기존 자료는 검색 색인만 다시 만들고, AI 분석은 다시 하지 않습니다).

## 주요 기능

- 끌어다 놓기·여러 파일·폴더 통째로·붙여넣기 → 파일 읽기 → 검색 준비 → Claude 분석(분류·요약·태그)
- 정리 단계 막대와 남은 시간, 실패 다시 시도·파일 바꾸기, 민감한 이름 확인, 같은 이름 파일 새 버전 묶기
- 검색(형태소 키워드 + 의미 검색, ‘이렇게 이해했어요’), AI 답변(문장마다 출처), 요약
- 연관성이 높은 자료(AI 호출 없이 제목·본문 유사도 + 의미 유사도, 근거 단어 표시)
- 최근 검색 기록(다시 열기), 외국어 자료 번역(원할 때만, 예상 시간·진행률), 메모 쓰기·편집·버전
- 자료 상세(원본 미리보기, 정보 고치기, 관련 자료), 원본 ZIP 내려받기, 3D 지도, 진행 상황, 설정
- 점검용 예시 파일: `samples/`(체크리스트는 `samples/README.md`)

## Claude 구독 연결

1. 내 PC에 Claude Code를 설치하고 내 구독 계정으로 로그인합니다.
2. PowerShell에서 `claude setup-token`(설치가 없으면 `npx.cmd -y @anthropic-ai/claude-code setup-token`)을 실행해 나온 토큰을
   `C:\mars\secrets\claude_token` 파일에 붙여넣습니다. **OneDrive 밖**에 두어 클라우드로 동기화되지 않게 합니다(위치는 `.env`의 `CLAUDE_TOKEN_PATH`).
3. `.env`에서 `AI_PROVIDER=claude`로 바꾸고 `docker compose up -d`를 다시 실행합니다.

`ANTHROPIC_API_KEY`가 설정돼 있으면 요금이 나올 수 있으므로 worker가 시작하지 않습니다.
Pro 요금제에 맞춰 기본 모델은 `claude-sonnet-5-5`, 한 번에 1개씩 분석합니다(설정 화면에서 바꿀 수 있음).
사용량 한도에 걸리면 AI 분석만 멈추고, 업로드·검색은 계속됩니다. 한도가 풀리면 자동으로 이어 갑니다.

## 구조(경량 헥사고날)

```
mars/
├─ docker-compose.yml, Dockerfile
├─ backend/src/mars/
│  ├─ domain/        자료(Item)·상태 변화·업무 규칙·질문 해석 (표준 라이브러리만)
│  ├─ application/   유스케이스와 포트(Protocol) — ingest, pipeline, search, items
│  ├─ adapters/      PostgreSQL·파일 저장·변환기·Claude·Kiwi·bge-m3·메모리(테스트용)
│  ├─ http/          FastAPI 경로(유스케이스를 부르기만 함)
│  ├─ worker.py      작업 큐 처리, AI 답변 부탁 받기(구독 토큰은 worker에만)
│  └─ bootstrap.py   조립 지점: 어떤 구현을 쓸지 여기서만 정함
├─ backend/tests/    단위·흐름·검색 테스트, PostgreSQL 계약 테스트
├─ web/              화면(프로토타입을 그대로 옮기고 API에 연결)
└─ scripts/          백업, 프로토타입 → 화면 변환 스크립트
```

층 규칙은 `import-linter`로 검사합니다(도메인은 다른 층을, 유스케이스는 어댑터를 가져오지 않음).

## 테스트

```powershell
docker compose run --rm --no-deps app pytest -q backend/tests          # 단위·흐름·검색(DB 없이)
docker compose run --rm -e TEST_DATABASE_URL=postgresql://mars:mars@db:5432/mars_test app pytest -q backend/tests
docker compose run --rm --no-deps -w /app/backend app lint-imports     # 층 규칙
```

프로토타입에서 찾은 버그(‘치과’ 검색이 모든 자료를 돌려줌, 한 글자 검색어, 실패 목록에서 다시 시도 중인 자료가 사라짐 등)는 회귀 테스트로 남겨 두었습니다.

## 백업과 복원

- 백업: `.\scripts\backup.ps1` → OneDrive의 `mars-backup` 폴더에 DB 덤프와 원본을 복사합니다.
- 복원: `Get-Content mars-db-날짜.sql | docker compose exec -T db psql -U mars -d mars` 후, 원본 폴더를 `C:\mars\data\originals`로 복사합니다.

## 설계서와 다르게 구현한 점(1차)

| 설계서 | 구현 | 이유 |
|---|---|---|
| 표 16개 | 자료 정보는 `items` 표 하나(jsonb)에 모으고, 검색 조각·작업·설정·연관 피드백·AI 기록만 따로 | 1인용 규모에서 단순함이 더 중요 |
| 화면: TypeScript + Vite | 프로토타입 JS를 변환 스크립트로 옮김(`scripts/frontend-port`) | 프로토타입과 화면을 똑같이 유지 |
| 연관 자료에 Claude 판단 | 근거 단어(TF‑IDF, 복합어는 한 개념) + bge-m3 의미 유사도(제목·태그·요약 조각) | Pro 사용량 절약. 실제 자료 검증: 틀린 추천 25%→0~10%, 놓침 50%→8% |
| AI 답변을 이벤트로 전달 | app → worker HTTP 부탁 | 구조가 단순하고 토큰은 여전히 worker에만 |
| hwp: pyhwp + LibreOffice | HWP 5.0 본문을 직접 읽음(olefile) | 이미지가 가볍고 암호·배포용 문서도 구분 |
| 유튜브 자막, 카톡 내보내기, 자동 가져오기 폴더 | 2·3단계 | 로드맵대로 |
