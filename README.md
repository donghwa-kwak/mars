# 기말고사 대체 프로젝트 — MARS

**MARS: 생성형 AI 기반 개인 자료 자동 분류·검색 시스템** (My AI Retrieval & Sorting System)

아무 파일이나 끌어다 놓으면 Claude가 읽고 분류·요약해 두었다가, 나중에 기억나는 대로 물어보면
원문과 요약을 찾아 주는 개인 자료 검색엔진입니다. 내 PC의 Docker에서만 돌고, AI는 내 Claude 구독(Pro)만 씁니다.

## 폴더 구성

| 폴더·파일 | 내용 |
|---|---|
| `문서/MARS_SRS_PRD.docx`, `.pdf` | 요구사항 명세(SRS)·제품 요구사항(PRD): 기능 요구사항 82개, 비기능 요구사항, 로드맵 |
| `문서/MARS_설계서.docx`, `.pdf` | 설계서: 경량 헥사고날 구조, 유스케이스, 포트·어댑터, API, DB, 화면 설계, 테스트 전략 |
| `프로토타입/MARS_프로토타입.html` | 화면 시안(HTML 한 파일, 브라우저로 바로 열기, 예시 데이터) |
| `mars/` | 실제 서비스 소스코드(Python FastAPI + PostgreSQL/pgvector + Claude Agent SDK + Docker) |
| `mars/README.md` | 실행 방법, 구조, 테스트, 백업, 설계서와 다르게 구현한 점 |
| `mars/samples/` | 기능 점검용 예시 파일 34개(생활·회사·학교·스크랩)와 점검 체크리스트 |

## 실행

```powershell
cd mars
docker compose up -d --build
```

브라우저에서 <http://127.0.0.1:8080> 을 엽니다. 처음 설정(Claude 구독 토큰, 의미 검색)은 `mars/README.md`를 보세요.

## 확인한 것(2026-12-01)

- 자동 테스트 95개(단위·흐름·검색·번역·검색 기록·의미 검색·PostgreSQL 계약)와 층 규칙 검사(import-linter) 통과
- 실제 Claude 구독으로 자료 분석·사진 판독·AI 답변·번역 시험
- 연관 자료 추천을 실제 자료 39개의 정답 묶음으로 검증: 놓친 같은 주제 짝 50% → 8%
