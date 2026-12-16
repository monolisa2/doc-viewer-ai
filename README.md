# 문서AI — 문서 뷰어 + AI 검색·요약 (MVP)

PDF, HWP, HWPX, DOCX, XLSX 문서를 올리면 웹에서 바로 보고, 올린 문서 안에서만 근거를 찾아
출처(문서·쪽)와 함께 답하는 서비스입니다. 요구사항은 [SPEC.md](SPEC.md)에 있습니다.

## 빠른 시작 (로컬, 서버 없이)

필요한 것: Docker(Compose v2.24 이상).

```bash
cp .env.example .env
```

`.env`에서 최소한 아래를 채웁니다.

```bash
openssl rand -base64 32   # 출력값을 AUTH_SECRET= 에 넣는다
```

- Google 로그인을 쓰려면 `AUTH_GOOGLE_ID`, `AUTH_GOOGLE_SECRET`
  (Google Cloud 콘솔 → OAuth 클라이언트, 승인된 리디렉션 URI: `http://localhost:3000/api/auth/callback/google`)
- Claude로 답변·요약하려면 `ANTHROPIC_API_KEY`
- 키 없이 먼저 돌려 보려면 `AUTH_DEV_LOGIN=1`(이메일만으로 로그인), `LLM_PROVIDER=mock`(추출식 대체 답변)

```bash
docker compose up -d --build
```

브라우저에서 http://localhost:3000 을 엽니다. 첫 빌드는 LibreOffice·임베딩 모델을 받느라 10분 안팎 걸립니다.
DB 마이그레이션은 web 컨테이너가 뜰 때 자동으로 적용됩니다(`/api/health`에서 확인).

### 구성 (컨테이너 5개)

| 서비스 | 역할 | 네트워크 |
|---|---|---|
| `web` | Next.js 16(App Router) 화면 + API, Auth.js 로그인 | 내부 + 외부(Google, Claude) |
| `worker` | 문서 처리 큐(추출 → 청킹 → 임베딩 → 요약) | 내부 + 외부(Claude) |
| `converter` | LibreOffice/rhwp 변환 전용, 업로드 파일을 직접 다루는 곳 | **네트워크 없음**, 읽기 전용 루트, 120초 타임아웃 |
| `embed` | 로컬 다국어 임베딩(fastembed, 키 불필요) | 내부 전용 |
| `db` | Postgres 16 + pgvector + pg_trgm | 내부 전용 |

## 환경 변수

`.env.example`에 전체 목록과 설명이 있습니다. **비밀 값은 `.env`에만 두고 커밋하지 않습니다.**

| 변수 | 필수 | 설명 |
|---|---|---|
| `AUTH_SECRET` | 예 | 세션 서명 키 (`openssl rand -base64 32`) |
| `AUTH_GOOGLE_ID`, `AUTH_GOOGLE_SECRET` | 운영 예 | Google OAuth 클라이언트 |
| `AUTH_URL` | 운영 예 | 접속 주소. 운영 설정에서는 `https://$DOMAIN`으로 자동 설정 |
| `ANTHROPIC_API_KEY` | `LLM_PROVIDER=anthropic`이면 예 | Claude API 키. 코드에는 넣지 않고 이 환경 변수로만 읽습니다 |
| `LLM_PROVIDER` | | `anthropic`(기본) 또는 `mock` |
| `LLM_MODEL` | | 기본 `claude-opus-5-5` |
| `LLM_EFFORT`, `LLM_SUMMARY_EFFORT` | | 답변 `medium`, 요약 `low` |
| `LLM_FALLBACKS` | | 거절 시 서버 측 대체 모델 사용(`default`) / 끄기(`off`) |
| `POSTGRES_USER/PASSWORD/DB` | | DB 계정. Compose가 `DATABASE_URL`을 만들어 줍니다 |
| `EMBEDDING_PROVIDER` | | `local`(기본, 키 없음) 또는 `openai_compatible` |
| `EMBEDDING_MODEL`, `EMBEDDING_DIM` | | 기본 `paraphrase-multilingual-MiniLM-L12-v2`, 384 |
| `EMBEDDING_URL`, `EMBEDDING_API_KEY` | 외부 API일 때 | `POST {URL}/embeddings` 형식의 제공사 |
| `MAX_UPLOAD_MB`, `DAILY_QUESTION_LIMIT`, `DAILY_UPLOAD_LIMIT` | | 50 / 30 / 20 |
| `USAGE_TIMEZONE` | | 하루 한도의 날짜 기준, 기본 `Asia/Seoul` |
| `AUTH_DEV_LOGIN` | | `1`이면 이메일 로그인(개발·자동 테스트 전용). 운영 설정에서는 강제로 꺼집니다 |
| `DOMAIN`, `ACME_EMAIL` | 운영 예 | HTTPS 도메인과 인증서 알림 메일 |

## 확인·평가 스크립트

```bash
node eval/run_eval.mjs
```

`/samples`의 가상 문서 7개를 올리고 `eval/questions.json`(정답 20문항 + 문서 밖 5문항)을 `/api/chat`에 보내,
필수 표현 포함 여부와 출처 쪽 일치 여부를 표로 출력합니다. 결과는 `eval/results/`에 저장됩니다.
개발 로그인 모드에서는 LLM과 무관한 **검색 재현율**(정답 쪽이 상위 8개 발췌에 들었는지)도 함께 보여 줍니다.

```bash
node eval/isolation_test.mjs
```

사용자 A의 세션으로 B의 문서·대화를 조회·다운로드·삭제·재시도·질문하면 모두 404인지,
A의 답변·출처·검색 결과에 B의 문서가 나오지 않는지 확인합니다.

운영 서버(개발 로그인 꺼짐)에 돌릴 때는 브라우저 쿠키를 넘깁니다.

```bash
SESSION_COOKIE='__Secure-authjs.session-token=...' node eval/run_eval.mjs --base https://docs.example.com
```

```bash
SESSION_COOKIE_A='__Secure-authjs.session-token=...' SESSION_COOKIE_B='__Secure-authjs.session-token=...' node eval/isolation_test.mjs --base https://docs.example.com
```

워커 단위 테스트:

```bash
cd worker && pip install -r requirements.txt pytest && pytest -q tests
```

### 로컬에서 확인한 결과 (mock LLM)

| 완료 기준 | 결과 |
|---|---|
| 5개 형식 ready + 뷰어 표시 | 통과 (Playwright로 PDF/DOCX/XLSX 캔버스, HWP/HWPX SVG 확인) |
| 20쪽 PDF 2분 안에 ready | 통과 (약 2초) |
| 평가 20문항 중 16 이상 | **mock으로는 10/20.** 검색 재현율은 20/20. 실제 Claude 점수는 키를 넣고 다시 재야 합니다 |
| 문서 밖 5문항 "찾지 못했습니다" | 5/5 |
| 사용자 격리 | 16/16 통과 |
| 삭제 후 데이터 없음 | documents·chunks 0행, 파일 디렉터리 없음, 답변의 인용은 "삭제된 문서"로 바뀜 |
| 스캔 PDF 배지, 깨진 파일 failed + 다음 문서 처리 | 통과 |
| 한도 초과 429 | 31번째 질문, 21번째 업로드 429 |

## 서버 배포 (Caddy + HTTPS)

준비: Ubuntu LTS 서버(4 vCPU, RAM 8GB, 디스크 50GB 이상), Docker, 서버 IP를 가리키는 도메인 A 레코드, 80·443 포트 개방.

1. 저장소를 서버에 받고 `.env`를 만든다(`.env.example` 참고). 운영에서는 다음을 반드시 넣는다.
   - `DOMAIN=docs.example.com`, `ACME_EMAIL=...`
   - `AUTH_SECRET`(새로 생성), `AUTH_GOOGLE_ID/SECRET`, `ANTHROPIC_API_KEY`, `LLM_PROVIDER=anthropic`
   - `POSTGRES_PASSWORD`를 긴 임의 값으로
   - `AUTH_DEV_LOGIN`은 비워 둔다(운영 설정이 어차피 `0`으로 덮어씀)
2. Google Cloud 콘솔의 OAuth 클라이언트에 `https://docs.example.com/api/auth/callback/google`을 리디렉션 URI로 추가한다.
3. 실행:

   ```bash
   docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
   ```

   `docker-compose.prod.yml`은 `web`의 3000 포트를 외부에서 닫고, `deploy/Caddyfile`로 Caddy를 앞에 둡니다.
   Caddy가 Let's Encrypt 인증서를 자동 발급·갱신하고, 업로드 본문을 55MB로 제한하며, `/api/chat`의 SSE는 버퍼링 없이 흘려보냅니다.
4. 확인:

   ```bash
   curl -s https://docs.example.com/api/health
   ```

5. Anthropic 콘솔에서 월 지출 상한을 건다(SPEC의 비용 상한).

업데이트:

```bash
git pull && docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

백업: `dbdata`(Postgres)와 `files`(원본·변환본) 볼륨을 함께 백업합니다. 예:

```bash
docker compose exec -T db pg_dump -U docai docai | gzip > backup-$(date +%F).sql.gz
```

## 임베딩 모델 바꾸기

임베딩은 교체 가능한 인터페이스입니다(`web/lib/embedding.ts`, `worker/app/embeddings.py`).

- 다른 로컬 모델: `EMBEDDING_MODEL`, `EMBEDDING_DIM`을 바꾸고 `docker compose build worker embed`(모델을 이미지에 미리 받아 둡니다)
- 외부 API: `EMBEDDING_PROVIDER=openai_compatible`, `EMBEDDING_URL`, `EMBEDDING_API_KEY`, `EMBEDDING_MODEL`, `EMBEDDING_DIM`

차원이 바뀌면 web이 시작할 때 마이그레이션이 차원 불일치를 알리고 멈춥니다. 기존 벡터를 지우고 다시 처리합니다.

```bash
docker compose stop web worker
docker compose exec -T db psql -U docai -d docai -c "DELETE FROM chunks; DROP INDEX chunks_embedding_hnsw_idx; ALTER TABLE chunks ALTER COLUMN embedding TYPE vector(768); CREATE INDEX chunks_embedding_hnsw_idx ON chunks USING hnsw (embedding vector_cosine_ops); UPDATE documents SET status='queued', attempts=0, error=NULL WHERE status IN ('ready','failed');"
docker compose up -d
```

(`768`은 새 `EMBEDDING_DIM`으로 바꿉니다.)

## 구현하면서 둔 가정

질문 없이 진행하라는 요청에 따라 아래와 같이 정했습니다.

1. **컨테이너 5개.** SPEC의 4개(web, worker, db, 변환) 구성에서, 업로드 파일을 여는 변환기를 네트워크 없는 별도 컨테이너로 떼고(SPEC 주의사항의 "변환기는 네트워크가 막힌 컨테이너"), 키 없이 도는 로컬 임베딩 서비스(`embed`)를 더했습니다.
2. **임베딩 기본값은 로컬 모델**(fastembed, `paraphrase-multilingual-MiniLM-L12-v2`, 384차원). SPEC은 외부 임베딩 API를 상정했지만, 키 없이 돌도록 하라는 요청에 따라 로컬을 기본으로 두고 `openai_compatible` 제공사로 바꿀 수 있게 했습니다.
3. **LLM 기본 모델은 `claude-opus-5-5`**(`LLM_MODEL`로 변경). 답변 effort `medium`, 요약 `low`. 거절 시 서버 측 fallback(`fallbacks: "default"`)을 켜 두었습니다(`LLM_FALLBACKS=off`로 끔).
4. **HWP/HWPX 뷰어는 `@rhwp/core`(WASM)로 브라우저에서 쪽 단위 SVG를 그립니다.** 읽기 전용 뷰어로 충분하다고 보고 편집기(iframe) 대신 코어 라이브러리를 썼습니다. 텍스트 추출도 rhwp를 먼저 써서 쪽 번호를 얻고, 실패하면 HWPX는 XML, HWP는 OLE 본문에서 직접 추출합니다.
5. **DOCX·XLSX는 LibreOffice로 PDF 변환본을 만들어 PDF.js로 보여 줍니다.** XLSX 출처는 시트 이름과, 변환된 PDF에서 그 시트가 시작하는 쪽을 함께 씁니다.
6. **스캔 PDF 판정:** 쪽당 추출 글자 수 평균이 50자 미만이면 검색·요약 불가로 표시하고(뷰어는 열림), OCR은 하지 않습니다(SPEC의 MVP 이후 과제).
7. **하루 한도의 "하루"는 `Asia/Seoul` 자정 기준**이며, 형식 거부·용량 초과로 거절된 업로드와 답변 생성 전에 실패한 질문은 한도에서 빼지 않거나 되돌립니다.
8. **실패한 문서의 "다시 시도"** 버튼과 API(`POST /api/documents/:id/retry`)를 두었습니다. 실패 카드의 사용성을 위해 추가했습니다.
9. **개발용 로그인**(`AUTH_DEV_LOGIN=1`)과 **mock LLM**(`LLM_PROVIDER=mock`)은 키 없이 로컬과 자동 테스트를 돌리기 위한 것으로, 운영 설정에서는 꺼집니다.
10. **개인정보 처리방침·이용약관은 초안**(`/privacy`, `/terms`)이며 시작 화면에 링크와 "문서 내용이 외부 LLM API로 전송됨" 안내를 걸었습니다. 법률 검토가 필요합니다.
11. 삭제된 문서를 인용한 과거 답변은 본문은 남기고, 출처 칩을 "삭제된 문서"로 바꿉니다(문서 ID·발췌를 남기지 않음).
12. 로그에는 문서 본문을 남기지 않습니다(오류는 예외 종류만 기록).

## 남은 일·한계

- **실제 Claude로 평가하지 못했습니다.** 이 환경에는 API 키가 없어, 가짜 API 서버로 요청 형식(모델, fallback beta, effort, 스트리밍, 구조화 출력, 후속 질문 재작성)과 응답 처리만 확인했습니다. 키를 넣고 `node eval/run_eval.mjs`로 16/20 기준을 확인해야 합니다.
- **Google 로그인은 리디렉션까지만 확인했습니다**(실제 OAuth 클라이언트 없이 `accounts.google.com`으로 302). 실제 클라이언트로 로그인해 봐야 합니다.
- **실제 서버 배포는 하지 않았습니다.** Caddy 설정은 검증(`caddy validate`)했고, 로컬 HTTPS(`localhost` 내부 인증서)로 로그인·업로드·SSE 스트리밍·55MB 제한을 확인했습니다.
- 회원 탈퇴 기능은 SPEC 기능 목록에 없어 만들지 않았습니다(DB는 users 삭제 시 문서·청크·대화가 연쇄 삭제되도록 외래 키를 걸어 두었으나, 파일 정리는 별도 작업이 필요합니다).
- rhwp는 개발이 빠른 프로젝트라 표·개체가 복잡한 한글 문서는 원본과 다르게 보일 수 있습니다.
