# 문서AI — 파일 변환 + 문서 뷰어 + AI 검색·요약

**워드·PDF·한글(HWP·HWPX) 파일을 서로 바꾸는** 변환 페이지(첫 화면, **로그인 없이** 사용)와,
문서를 올리면 웹에서 바로 보고 올린 문서 안에서만 근거를 찾아 출처(문서·쪽)와 함께 답하는 기능이 있습니다.
처음 요구사항(뷰어+AI)은 [SPEC.md](SPEC.md)에, 변환 기능은 아래 "파일 변환"에 있습니다.

## Windows에서 처음 실행하기 (초보자용)

처음 한 번만 30분쯤 걸립니다. 명령은 모두 **PowerShell**에 붙여 넣으면 됩니다
(시작 메뉴에서 "PowerShell" 검색 → 실행).

### 1단계. Docker Desktop 설치

1. https://www.docker.com/products/docker-desktop/ 에서 **Download for Windows**를 받아 설치합니다.
   설치 중 "Use WSL 2" 항목은 켜 둔 채로 진행합니다. 재부팅하라고 하면 재부팅합니다.
2. Docker Desktop을 실행하고, 왼쪽 아래가 초록색 **Engine running**이 될 때까지 기다립니다.
   처음 실행 때 WSL 업데이트를 하라고 하면 안내대로 합니다.
3. 메모리: PC 메모리가 8GB라면 아래 [8GB 노트북을 서버로 쓰기](#8gb-노트북을-서버로-쓰기-docker-desktop--wsl2-cloudflare-tunnel)대로 WSL 메모리를 5GB로 정하고 저사양 프로필을 켭니다(실측 대기 약 0.7GB, 사용 중 최대 약 1.5GB).
4. PowerShell에서 확인합니다. 버전 숫자가 나오면 됩니다.

```powershell
docker compose version
```

### 2단계. 소스 받기

GitHub 저장소 화면의 **Code → Download ZIP**으로 받아 압축을 풉니다(예: `C:\doc-viewer-ai`).
Git을 쓴다면 `git clone`으로 받아도 됩니다. 그다음 PowerShell에서 그 폴더로 이동합니다.

```powershell
cd C:\doc-viewer-ai
```

### 3단계. 설정 파일(.env) 만들기

```powershell
copy .env.example .env
```

로그인 암호화 키를 만듭니다. 아래 명령이 출력한 한 줄(영문·숫자 44자 안팎)을 복사해 둡니다.

```powershell
docker run --rm alpine sh -c "head -c 32 /dev/urandom | base64"
```

메모장으로 `.env`를 엽니다.

```powershell
notepad .env
```

아래 줄들을 찾아 값을 바꾸고 저장합니다(`=` 앞뒤에 띄어쓰기 없이).

```
POSTGRES_PASSWORD=아무 긴 문자열
AUTH_SECRET=위에서 복사한 한 줄
AUTH_DEV_LOGIN=1
LLM_PROVIDER=mock
```

- `AUTH_DEV_LOGIN=1`: Google 설정 없이 이메일만으로 로그인합니다(내 PC에서 써 볼 때만).
- `LLM_PROVIDER=mock`: Claude API 키 없이 돌려 봅니다. 답변 품질은 낮습니다.
  결제 없이 실제 AI로 써 보려면 `LLM_PROVIDER=gemini`, `GEMINI_API_KEY=발급받은 키`로 바꿉니다
  ([Gemini로 무료 테스트하기](#gemini로-무료-테스트하기-결제-없이) 참고).
  Claude로 쓰려면 `LLM_PROVIDER=anthropic`, `ANTHROPIC_API_KEY=발급받은 키`로 바꿉니다
  (키는 https://console.anthropic.com 에서 발급, 이 파일에만 적고 다른 곳에 올리지 않습니다).

### 4단계. 실행

```powershell
docker compose up -d --build
```

처음에는 프로그램(LibreOffice, 한글 글꼴, 임베딩 모델)을 받느라 10~20분 걸립니다.
끝나면 상태를 확인합니다. 다섯 줄 모두 `Up`(또는 `healthy`)이면 됩니다.

```powershell
docker compose ps
```

### 5단계. 브라우저에서 열기

브라우저에서 **http://localhost:3000** 을 엽니다. 첫 화면에서 로그인 없이 바로 **파일 변환**을 쓸 수 있습니다.
문서 보관·질문은 오른쪽 위 **로그인** → 이메일을 아무거나 넣고 **개발용 로그인** →
**내 문서**에서 파일을 끌어다 놓고, 처리가 끝나면 문서를 열거나 **질문** 화면에서 물어봅니다.

### 끄기·다시 켜기·문제가 생겼을 때

| 하고 싶은 일 | 명령 |
|---|---|
| 끄기(데이터는 남음) | `docker compose down` |
| 다시 켜기 | `docker compose up -d` |
| `.env`를 고친 뒤 반영 | `docker compose up -d --force-recreate` |
| 소스를 새로 받은 뒤 반영 | `docker compose up -d --build` |
| 오류 내용 보기 | `docker compose logs --tail 50 web worker` |
| 데이터까지 모두 지우고 처음부터 | `docker compose down -v` (올린 문서·계정이 모두 사라집니다) |

- `localhost:3000`이 안 열림: `docker compose ps`에서 `web`이 `Up`인지 보고, 막 켰다면 1분쯤 기다립니다.
- `port is already allocated`: 다른 프로그램이 3000번을 씁니다. `.env`에 `WEB_PORT=3001`을 넣고 다시 켠 뒤 `http://localhost:3001`로 엽니다(이때 `AUTH_URL=http://localhost:3001`도 함께).
- `.env`를 메모장으로 저장할 때 이름이 `.env.txt`가 되지 않게 합니다(`dir` 명령으로 확인).

## 8GB 노트북을 서버로 쓰기 (Docker Desktop + WSL2, Cloudflare Tunnel)

메모리 8GB인 Windows 노트북 한 대로 서비스를 열어 두는 방법입니다. 순서는 세 단계입니다.

1. WSL2가 쓸 메모리를 5GB로 묶습니다.
2. **저사양 프로필**(`docker-compose.lowmem.yml`)로 컨테이너마다 메모리 상한을 둡니다.
3. 외부 공개는 **Cloudflare Tunnel**(무료)로 합니다. 공유기 포트를 열거나 고정 IP, 인증서를 준비할 필요가 없습니다.

### 1. WSL2 메모리를 5GB로 제한 (.wslconfig)

Docker Desktop(WSL2)은 기본으로 PC 메모리의 절반 이상을 가져가고 잘 돌려주지 않습니다. 5GB로 묶어 Windows가 3GB를 쓰게 합니다.
PowerShell에서 메모장으로 엽니다(없으면 새로 만들어집니다).

```powershell
notepad "$env:USERPROFILE\.wslconfig"
```

아래 내용을 넣고 저장합니다. 파일 이름이 `.wslconfig.txt`가 되지 않게 주의하세요.

```ini
[wsl2]
memory=5GB
processors=4
swap=4GB
```

그다음 WSL을 껐다 켭니다. Docker Desktop을 종료한 뒤 아래 명령을 실행하고, Docker Desktop을 다시 실행합니다.

```powershell
wsl --shutdown
```

Docker Desktop → Settings → Resources에 WSL 메모리가 약 5GB로 보이면 됩니다.
`docker info`의 `Total Memory`로도 확인할 수 있습니다.

### 2. 저사양 프로필 켜기

`.env`에 아래 두 줄을 넣습니다. 이후로는 `docker compose up -d --build` 같은 평소 명령이 저사양 프로필로 돕니다.
`COMPOSE_PATH_SEPARATOR=:`는 Windows에서도 `:`로 파일을 구분하게 하는 줄이라 그대로 둡니다.

```
COMPOSE_PATH_SEPARATOR=:
COMPOSE_FILE=docker-compose.yml:docker-compose.lowmem.yml
```

저사양 프로필이 하는 일:

| 서비스 | 메모리 상한(기본) | 그 밖의 설정 |
|---|---|---|
| db (Postgres) | 384MB | `shared_buffers=128MB`, 연결 40개 |
| embed (임베딩) | 1GB | 리랭킹을 켜면 2GB로(`EMBED_MEM_LIMIT=2g`) |
| converter (LibreOffice·rhwp·OCR) | 1GB | OCR 스레드 1개 |
| worker | 256MB | |
| web (Next.js) | 384MB | Node 힙 256MB |
| cloudflared(터널을 쓸 때) | 128MB | |
| **합계** | **3.0GB**(터널 포함 3.2GB) | 리랭킹을 켜면 4.2GB |

무거운 기능 두 가지는 **기본으로 꺼져 있고**, `.env`에서 켭니다. 바꾼 뒤에는 `docker compose up -d --force-recreate`로 반영합니다.

| 기능 | 켜는 방법 | 메모리 영향(실측) |
|---|---|---|
| 스캔 PDF 글자 인식(OCR) | `OCR_ENABLED=1` | 쪽마다 tesseract를 잠깐 띄웁니다. 변환기 최대 약 0.5GB로 상한 1GB 안입니다. 상시 사용량은 늘지 않습니다 |
| 검색 재정렬(리랭킹) | `RERANK_PROVIDER=local`과 `EMBED_MEM_LIMIT=2g` | embed가 상시 **약 0.9GB 더** 씁니다(0.6GB에서 1.5GB로). 질문마다 약 3초가 더 걸립니다 |

상한은 `DB_MEM_LIMIT`, `EMBED_MEM_LIMIT`, `CONVERTER_MEM_LIMIT`, `WORKER_MEM_LIMIT`, `WEB_MEM_LIMIT`로 바꿉니다.

### 실제 측정한 메모리 사용량

이 저장소의 개발 환경(Linux, Docker 29)에서 저사양 프로필 그대로 측정했습니다.
- 측정 작업: 샘플 문서 7개(20쪽 PDF, HWP, HWPX, DOCX, XLSX, 스캔 PDF 등) 올리기·처리, 질문 25개(Gemini), 파일 변환 29건
- 측정 방법: `docker stats`를 1~2초마다 기록. 파일 캐시는 빼고 셌습니다.

| 상태 | db | embed | converter | worker | web | 합계 |
|---|---|---|---|---|---|---|
| 기본 프로필, 켜 두고 대기 | 23MB | 601MB | 12MB | 47MB | 51MB | **약 0.73GB** |
| 기본 프로필, 위 작업 중 최대 | 71MB | 718MB | 549MB(LibreOffice 변환) | 66MB | 70MB | **약 1.5GB**(서비스별 최대의 합) |
| OCR·리랭킹 켬, 대기 | 23MB | 1,509MB | 11MB | 47MB | 49MB | **약 1.6GB** |
| OCR·리랭킹 켬, 위 작업 중 최대 | 28MB | 1,744MB | 164MB(OCR) | 47MB | 69MB | **약 2.1GB**(서비스별 최대의 합) |

- 위 작업을 하는 동안 **메모리 부족 종료(OOM)는 0건**이었고, 컨테이너가 다시 시작되지도 않았습니다. 이때의 결과는 기존 문항 20/20, 문서에 없는 질문 5/5, 변환 29/29였고, OCR을 켰을 때 스캔본 문항 4/4였습니다.
- 처음 시험한 embed 상한 768MB는 실제 사용량 677MB에 너무 가까워서 1GB로 올렸습니다.
- 그래서 WSL2 5GB 안에 컨테이너 상한 합계 3.0~3.2GB와 Docker·리눅스 자체 몫이 들어가고, 나머지는 여유로 남습니다.
- Postgres는 문서가 많아질수록 캐시를 더 씁니다(상한 384MB 안).
- cloudflared는 메모리를 따로 측정하지 못했습니다. 상한은 128MB입니다.
- 첫 빌드(`--build`)는 Next.js 빌드와 LibreOffice 설치 때문에 메모리를 더 씁니다. 빌드할 때는 다른 프로그램을 닫아 두세요.

### 3. Cloudflare Tunnel로 외부 공개 (무료)

노트북에서 Cloudflare로 바깥쪽 연결만 만들기 때문에 공유기 설정이 필요 없습니다.
Cloudflare가 HTTPS 인증서를 대신 처리하므로 Caddy(`docker-compose.prod.yml`)는 쓰지 않습니다.

준비:
- Cloudflare 계정(무료)
- **Cloudflare에 연결된 도메인 하나**
  - 도메인 구입비는 별도입니다. 이미 가진 도메인이라면 네임서버를 Cloudflare로 바꾸면 됩니다.
  - 계정 없이 쓰는 임시 터널(`trycloudflare.com`)은 주소가 매번 바뀝니다. Google 로그인 리디렉션 URI를 등록할 수 없어 이 서비스에는 맞지 않습니다.

1. Cloudflare 대시보드에서 **Zero Trust → Networks → Tunnels → Create a tunnel**로 갑니다.
   - 커넥터 종류는 **Cloudflared**, 이름은 예를 들어 `docai`로 정합니다.
   - 메뉴 이름은 바뀔 수 있습니다.
2. 설치 안내 화면에서 **Docker**를 고르면 `docker run cloudflare/cloudflared:latest tunnel --no-autoupdate run --token eyJ...` 명령이 보입니다.
   - `--token` 뒤의 긴 값만 복사합니다. 이 명령은 실행하지 않습니다(컨테이너는 compose가 띄웁니다).
3. **Public Hostname**을 추가합니다.
   - Subdomain: `docs`, Domain: 내 도메인
   - Service Type: **HTTP**, URL: **`web:3000`**
4. `.env`에 아래 값을 넣습니다. 토큰은 이 파일에만 두고, 화면 캡처나 메신저로 보내지 마세요.

   ```
   COMPOSE_FILE=docker-compose.yml:docker-compose.lowmem.yml:docker-compose.tunnel.yml
   CLOUDFLARE_TUNNEL_TOKEN=복사한 토큰
   TUNNEL_HOSTNAME=docs.example.com
   ```

5. 반영합니다.

   ```powershell
   docker compose up -d --force-recreate
   ```

   확인 방법:
   - `docker compose logs cloudflared --tail 20`에 `Registered tunnel connection`이 보이면 연결된 것입니다.
   - 브라우저에서 `https://docs.example.com`이 열리면 됩니다.

6. Google 로그인을 켭니다. OAuth 클라이언트의 승인된 리디렉션 URI에 `https://docs.example.com/api/auth/callback/google`을 넣습니다.
   - 클라이언트 만드는 단계는 `docs/google-login.md`에 있습니다.
   - `.env`의 `AUTH_GOOGLE_ID`, `AUTH_GOOGLE_SECRET`을 채우고 다시 `docker compose up -d --force-recreate`를 실행합니다.

`docker-compose.tunnel.yml`이 함께 바꾸는 것:
- `AUTH_URL`을 `https://TUNNEL_HOSTNAME`으로 맞춥니다.
- 개발용 로그인(`AUTH_DEV_LOGIN`)을 **항상 끕니다**.
- web 포트를 `127.0.0.1`에만 엽니다. 노트북 자신만 `http://localhost:3000`으로 들어가고, 같은 와이파이의 다른 기기에서는 열리지 않습니다. 외부 접속은 터널로만 됩니다.
- 비회원 변환 한도는 Cloudflare가 넘겨주는 실제 접속 IP(`CF-Connecting-IP`)를 기준으로 셉니다.

Cloudflare 무료 플랜의 제약:
- 요청 한 번에 100MB까지 올릴 수 있습니다. 앱 자체 상한이 50MB라 문제없습니다.
- 응답이 100초 안에 시작되지 않으면 끊깁니다. 답변은 스트리밍으로 바로 시작되므로 문제없습니다.

### 노트북을 계속 켜 두기

- Windows 설정 → 전원: "전원 연결 시 절전 모드 안 함"으로 둡니다. 덮개를 닫아도 계속 돌게 하려면 제어판 전원 옵션의 "덮개를 닫으면"을 "아무 것도 안 함"으로 바꿉니다.
- Docker Desktop → Settings → General: **Start Docker Desktop when you sign in**을 켭니다.
  - 컨테이너는 `restart: unless-stopped`라서 Docker가 켜지면 함께 올라옵니다.
  - Windows 업데이트로 재부팅되면 사용자가 로그인해야 Docker Desktop이 다시 켜집니다.
- 노트북이 꺼지면 서비스도 멈춥니다. 늘 켜져 있어야 한다면 나중에 클라우드 서버로 옮기세요([서버 배포](#서버-배포-caddy--https)).

## 빠른 시작 (macOS·Linux, 개발자용)

필요한 것: Docker(Compose v2.24 이상).

```bash
cp .env.example .env
```

`.env`에서 최소한 아래를 채웁니다.

```bash
openssl rand -base64 32   # 출력값을 AUTH_SECRET= 에 넣는다
```

- Google 로그인을 쓰려면 `AUTH_GOOGLE_ID`, `AUTH_GOOGLE_SECRET`
  (만드는 법: [docs/google-login.md](docs/google-login.md), 내 PC용 리디렉션 URI: `http://localhost:3000/api/auth/callback/google`)
- Claude로 답변·요약하려면 `ANTHROPIC_API_KEY`
- 결제 없이 Gemini 무료 등급으로 답변·요약하려면 `LLM_PROVIDER=gemini`, `GEMINI_API_KEY`
- 키 없이 먼저 돌려 보려면 `AUTH_DEV_LOGIN=1`(이메일만으로 로그인), `LLM_PROVIDER=mock`(추출식 대체 답변)

```bash
docker compose up -d --build
```

브라우저에서 http://localhost:3000 을 엽니다. 첫 빌드는 LibreOffice·임베딩 모델을 받느라 10분 안팎 걸립니다.
DB 마이그레이션은 web 컨테이너가 뜰 때 자동으로 적용됩니다(`/api/health`에서 확인).

### 구성 (컨테이너 5개)

| 서비스 | 역할 | 네트워크 |
|---|---|---|
| `web` | Next.js 16(App Router) 화면 + API, Auth.js 로그인 | 내부 + 외부(Google, Claude 또는 Gemini) |
| `worker` | 문서 처리 큐(추출 → 청킹 → 임베딩 → 요약) | 내부 + 외부(Claude 또는 Gemini) |
| `converter` | 업로드 파일을 여는 모든 작업(LibreOffice 변환, rhwp, PDF·XLSX·HWPX·HWP 텍스트 추출) | **네트워크 없음**, 읽기 전용 루트, 작업당 120초·1.5GB 제한 |
| `embed` | 로컬 다국어 임베딩(fastembed, 키 불필요) + 검색 재정렬(cross-encoder) | 내부 전용 |
| `db` | Postgres 16 + pgvector + pg_trgm | 내부 전용 |

## 환경 변수

`.env.example`에 전체 목록과 설명이 있습니다. **비밀 값은 `.env`에만 두고 커밋하지 않습니다.**

| 변수 | 필수 | 설명 |
|---|---|---|
| `AUTH_SECRET` | 예 | 세션 서명 키 (`openssl rand -base64 32`) |
| `AUTH_GOOGLE_ID`, `AUTH_GOOGLE_SECRET` | 운영 예 | Google OAuth 클라이언트 |
| `AUTH_URL` | 운영 예 | 접속 주소. 운영 설정에서는 `https://$DOMAIN`으로 자동 설정 |
| `ANTHROPIC_API_KEY` | `LLM_PROVIDER=anthropic`이면 예 | Claude API 키. 코드에는 넣지 않고 이 환경 변수로만 읽습니다 |
| `GEMINI_API_KEY` | `LLM_PROVIDER=gemini`이면 예 | Google Gemini API 키(무료 등급 가능). 이 환경 변수로만 읽고 요청 헤더로만 보냅니다 |
| `LLM_PROVIDER` | | `anthropic`(기본), `gemini`, `mock` 중 하나. 이 한 줄로 전환합니다 |
| `LLM_MODEL` | | 비우면 공급자 기본값: `claude-opus-5-5` / `gemini-3.5-flash-lite`. 다른 공급자의 모델명이면 무시 |
| `LLM_EFFORT`, `LLM_SUMMARY_EFFORT` | | 답변 `medium`, 요약 `low` (Gemini에서는 `thinkingLevel`로 전달) |
| `LLM_FALLBACKS` | | (anthropic 전용) 거절 시 서버 측 대체 모델 사용(`default`) / 끄기(`off`) |
| `LLM_MAX_RETRIES`, `LLM_TIMEOUT_SEC` | | (gemini) 429·5xx 재시도 횟수 5, 호출 제한 시간 120초 |
| `POSTGRES_USER/PASSWORD/DB` | | DB 계정. Compose가 `DATABASE_URL`을 만들어 줍니다 |
| `EMBEDDING_PROVIDER` | | `local`(기본, 키 없음) 또는 `openai_compatible` |
| `EMBEDDING_MODEL`, `EMBEDDING_DIM` | | 기본 `paraphrase-multilingual-MiniLM-L12-v2`, 384 |
| `RERANK_PROVIDER`, `RERANK_CANDIDATES`, `RERANK_MODEL` | | 검색 재정렬 `local`(기본)/`off`, 재정렬할 후보 20개, 모델 `onnx-community/bge-reranker-v2-m3-ONNX`(int8) |
| `EMBEDDING_URL`, `EMBEDDING_API_KEY` | 외부 API일 때 | `POST {URL}/embeddings` 형식의 제공사 |
| `MAX_UPLOAD_MB`, `DAILY_QUESTION_LIMIT`, `DAILY_UPLOAD_LIMIT`, `DAILY_CONVERSION_LIMIT`, `DAILY_GUEST_CONVERSION_LIMIT` | | 50 / 30 / 20 / 30 / 20 |
| `USAGE_TIMEZONE` | | 하루 한도의 날짜 기준, 기본 `Asia/Seoul` |
| `OCR_ENABLED`, `OCR_LANG`, `OCR_MAX_PAGES` | | 스캔 쪽 OCR 켜기(기본 `1`), 언어 `kor+eng`, 문서당 최대 50쪽. `OCR_DPI`(300), `OCR_PSM`(6), `OCR_JOB_TIMEOUT_SEC`(900)도 있음 |
| `COMPOSE_FILE`, `COMPOSE_PATH_SEPARATOR` | 노트북 | 저사양 프로필·터널 파일을 기본으로 쓰게 함(`docker-compose.yml:docker-compose.lowmem.yml[:docker-compose.tunnel.yml]`, 구분자 `:`) |
| `DB_MEM_LIMIT`, `EMBED_MEM_LIMIT`, `CONVERTER_MEM_LIMIT`, `WORKER_MEM_LIMIT`, `WEB_MEM_LIMIT` | | 저사양 프로필의 서비스별 메모리 상한(384m / 1g / 1g / 256m / 384m) |
| `CLOUDFLARE_TUNNEL_TOKEN`, `TUNNEL_HOSTNAME` | 터널 | Cloudflare Tunnel 토큰과 공개 주소(예 `docs.example.com`) |
| `AUTH_DEV_LOGIN` | | `1`이면 이메일 로그인(개발·자동 테스트 전용). 운영 설정에서는 강제로 꺼집니다 |
| `DOMAIN`, `ACME_EMAIL` | 운영 예 | HTTPS 도메인과 인증서 알림 메일 |

## 확인·평가 스크립트

| 스크립트 | 확인하는 것 |
|---|---|
| `node eval/run_eval.mjs` | 정답 20문항 + 문서 밖 5문항의 정답·출처 쪽 일치(SPEC 완료 기준) |
| `node eval/retrieval_eval.mjs` | LLM 없이 검색 순위만: 재정렬 켬/끔의 정답 위치 상위 1·3·5·8 포함률과 MRR(기본 문항 + 바꿔 말한 20문항). 무료 한도를 쓰지 않음 |
| `node eval/isolation_test.mjs` | 다른 사용자의 문서·대화 조회·다운로드·삭제·재시도·질문이 모두 404, 다른 출처(CSRF) 요청 403, 탈퇴가 다른 사용자에 영향 없음 |
| `node eval/convert_test.mjs` | 비회원으로 변환 13가지 조합을 실제로 돌려 결과가 진짜 그 형식인지·본문 글자가 남는지, 지원 안 하는 조합 400, 가짜 파일 415, 다른 비회원·회원 변환 404 |
| `node eval/conversation_test.mjs` | 대화 이름 바꾸기·삭제, 마지막 답 다시 만들기(앞 메시지는 그대로) |
| `node eval/related_test.mjs` | 관련 문서 추천: 사본이 1위, 주제가 같은 문서끼리 상위, 무관한 문서 제외, 남의 문서 없음·404 |
| `node eval/deletion_test.mjs --docker` | 문서 삭제·회원 탈퇴(처리 중 탈퇴 포함) 뒤 API·DB 행·파일 볼륨에 데이터가 남지 않음 |
| `cd worker && pytest -q tests` | 형식별 추출, 표 추출, 청킹, 압축 폭탄 차단 등 워커 단위 테스트 |

세 스크립트 모두 `AUTH_DEV_LOGIN=1`인 로컬 서버에서 실행마다 새 테스트 계정을 만들어 씁니다.
Node 22가 없으면(Windows 등) Docker로 돌립니다.

```bash
docker run --rm -v "$PWD:/w" -w /w node:22-bookworm-slim node eval/run_eval.mjs --base http://host.docker.internal:3000
```

(Linux에서는 `--add-host host.docker.internal:host-gateway`를 더합니다. PowerShell에서는 `$PWD` 대신 `${PWD}`.)

### Claude 키를 넣고 평가하기 (16/20 기준 확인)

1. `.env`를 고칩니다. 평가 스크립트가 쓰는 개발 로그인은 켜 둡니다(내 PC에서만).

   ```
   LLM_PROVIDER=anthropic
   ANTHROPIC_API_KEY=발급받은 키
   AUTH_DEV_LOGIN=1
   ```

2. 설정을 반영합니다.

   ```bash
   docker compose up -d --force-recreate web worker
   ```

3. 평가를 돌립니다. 실행마다 새 계정을 만들어 샘플 7개를 올리고(요약도 Claude가 만듦) 25문항을 묻습니다.

   ```bash
   node eval/run_eval.mjs
   ```

4. 결과 읽기:
   - 표의 `답`은 필수 표현(예: "19일", 띄어쓰기 무시)이 답에 다 들어 있는지, `출처`는 정답 문서·쪽이 출처 칩에 있는지입니다. 둘 다 O여야 PASS입니다.
   - `정답+출처 일치: N/20`이 **16 이상**, `"찾지 못했습니다": 5/5`면 SPEC 완료 기준 통과입니다(스크립트 종료 코드 0).
   - `검색 재현율`과 `근거 포함`은 LLM과 무관한 지표입니다. 둘이 20/20인데 정답이 낮으면 프롬프트·effort 문제이고, 이 둘이 낮으면 검색·청킹 문제입니다.
   - 문항별 전체 답변은 `eval/results/<시각>.json`에 남습니다. 실패 문항은 거기서 답과 출처를 확인합니다.
5. 점수가 모자라면 한 번에 하나씩 바꾸고 다시 돌려 비교합니다: `LLM_EFFORT=high`(답변 effort), `SEARCH_FINAL_K`(발췌 개수, 기본 8),
   `CHUNK_SIZE`(조각 크기, 기본 800, 바꾸면 문서를 다시 올려야 함), 프롬프트(`web/lib/llm.ts`의 `SYSTEM_PROMPT`).

비용 참고: 한 번 돌리면 질문 25회(각 발췌 8개, 입력 수천 토큰)와 문서 요약 7건이 Claude로 갑니다.
Anthropic 콘솔의 사용량 화면에서 실제 비용을 확인하고 월 지출 상한을 걸어 두세요.

### mock 정답률 10/20의 원인

mock(`LLM_PROVIDER=mock`)은 키 없이 화면과 자동 테스트를 돌리기 위한 **추출식 흉내**입니다. 질문 낱말이 가장 많이 겹치는
한 줄과 그 뒤 몇 줄을 그대로 돌려줄 뿐이라, 표의 행·열을 맞춰 읽거나(q02·q06·q12·q14) 두 문서를 합치거나(q18~q20)
낱말이 다르게 쓰인 문장(q01·q07·q17)은 답하지 못합니다. 검색 재현율(정답 쪽이 발췌에 있음)과 근거 포함(필수 표현이 발췌문에 있음)은
모두 20/20이므로, 실제 Claude 점수는 키를 넣고 위 절차로 재야 합니다. Claude 답변 품질을 위해 이번에 바꾼 것은 아래와 같습니다.

- **PDF·DOCX 표를 마크다운 표로 추출**: 이전에는 표가 "근속연수 / 연차휴가 일수 / 1 년 / 15 일 …"처럼 한 줄에 한 칸씩 풀려 행·열 관계가 사라졌습니다. 이제 `| 10 년 | 19 일 |`처럼 행이 보존되고, 표 글자가 본문에 두 번 들어가지 않습니다.
- **표 조각에 표 설명을 붙임**: 표 바로 앞 문단(예: "제21 조(숙박비 기준) 출장 숙박비 상한은 지역별로 아래와 같습니다.")을 표 조각 앞에 넣어 "무엇의 표인지"가 검색과 답변 모두에 남습니다.
- **프롬프트**: 표 읽는 법, 숫자·단위를 원문 그대로, 여러 부분·여러 문서 질문은 부분마다 근거 번호, 일부만 찾았을 때의 답 방식, 본문에 파일명·쪽을 쓰지 않기(출처 칩이 보여 줌)를 명시했습니다.
- **대화 기록에서 이전 [n] 표기 제거**: 이전 답의 [1]은 새 질문의 발췌문 1과 다른 조각이라 혼동을 주므로 뺍니다.
- **출처 처리 버그 수정**: 답에 "찾지 못했습니다" 문구가 일부만 섞여 있어도 출처 칩을 모두 버리던 문제, `[1, 3]` 형식의 출처를 못 읽던 문제를 고쳤습니다.

운영 서버(개발 로그인 꺼짐)에서 평가할 때는 브라우저 쿠키를 넘깁니다(테스트용 계정으로).

```bash
SESSION_COOKIE='__Secure-authjs.session-token=...' node eval/run_eval.mjs --base https://docs.example.com
```

```bash
SESSION_COOKIE_A='__Secure-authjs.session-token=...' SESSION_COOKIE_B='__Secure-authjs.session-token=...' node eval/isolation_test.mjs --base https://docs.example.com
```

`deletion_test.mjs`는 계정을 실제로 지우므로 운영 서버에서는 돌리지 않습니다.

### Gemini로 무료 테스트하기 (결제 없이)

Google AI Studio의 무료 등급 키로 실제 LLM 답변·요약과 평가를 돌릴 수 있습니다. 카드 등록이 필요 없습니다.

1. https://aistudio.google.com/apikey 에 Google 계정으로 들어가 **Create API key**로 키를 만듭니다.
2. `.env`에서 아래 세 줄을 바꿉니다. Claude로 돌아갈 때는 `LLM_PROVIDER=anthropic` 한 줄만 바꾸면 됩니다
   (`LLM_MODEL`을 비워 두면 공급자별 기본 모델을 씁니다).

   ```
   LLM_PROVIDER=gemini
   GEMINI_API_KEY=발급받은 키
   AUTH_DEV_LOGIN=1
   ```

3. 반영하고 평가를 돌립니다. 무료 등급은 **분당 호출 수 한도**가 있어 질문 사이에 6초씩 쉬게 합니다.
   한도(429)나 일시 과부하(503)에 걸리면 서버가 Google이 알려 준 시간만큼 기다렸다가 다시 보내고(`LLM_MAX_RETRIES`, 기본 5회),
   그래도 실패한 질문은 평가 스크립트가 15초부터 두 배씩(최대 90초) 기다려 4번까지 다시 묻습니다(`--retries`).

   ```bash
   docker compose up -d --force-recreate
   ```

   ```bash
   node eval/run_eval.mjs --delay 6000
   ```

   한 번 돌리면 질문 25회와 문서 요약 7건(약 32번 호출)이 가고 10분 안팎 걸립니다. 하루 호출 한도도 있으므로
   여러 번 돌릴 때는 `--email eval-gemini@example.com`처럼 같은 계정을 쓰면 이미 처리된 문서를 다시 올리지 않습니다.
4. 기본 모델은 `gemini-3.5-flash-lite`입니다. `gemini-3.5-flash`는 무료 등급 한도가 **모델당 하루 20회**라
   평가 한 번(약 32회)도 끝나지 않아 기본값에서 뺐습니다. 다른 모델은 `LLM_MODEL=gemini-3.5-flash`처럼 바꿉니다
   (모델별 무료 한도는 https://aistudio.google.com/rate-limit 에서 확인). 하루 한도를 넘으면 기다려도 풀리지 않으므로
   서버는 다시 보내지 않고 바로 오류를 내며, 평가 스크립트는 3문항이 연달아 실패하면 멈춥니다.
   `LLM_EFFORT`는 Gemini의 `thinkingLevel`로 전달됩니다.

주의: 무료 등급에서는 Google이 입력·출력을 제품 개선에 쓸 수 있습니다. **가상 샘플 문서로 시험할 때만** 쓰고,
실제 업무 문서·개인정보를 올리는 운영 환경에서는 유료 등급(또는 Claude)을 씁니다.

#### Gemini로 실제 평가한 결과 (2026-12-16)

이 저장소 개발 환경에서 무료 등급 키로 `node eval/run_eval.mjs --delay 6000`을 돌린 결과입니다(Compose 대신 같은 구성을 로컬 프로세스로 띄움, pgvector 1.0).
프롬프트·청킹은 바꾸지 않았습니다(첫 회차부터 기준 통과).

| 회차 | 모델 | 정답+출처 일치 | 문서 밖 "찾지 못했습니다" | 비고 |
|---|---|---|---|---|
| 0 | `gemini-3.5-flash` | 측정 불가 | – | 요약 7건 + 질문 13개쯤에서 **하루 20회 한도** 초과(429 `GenerateRequestsPerDayPerProjectPerModel-FreeTier`)로 중단 |
| 1 | `gemini-3.5-flash-lite` (`LLM_MODEL` 지정) | **20/20** | **5/5** | 문서는 0회차에 처리된 것 재사용. 분당 한도 429 2번, 자동 재시도로 통과 |
| 2 | 기본값(`LLM_PROVIDER=gemini`만 설정) | **20/20** | **5/5** | 새 계정으로 업로드·요약(Gemini)부터 다시. 분당 한도 429 1번·503 1번, 자동 재시도로 통과 |

검색 재현율·근거 포함은 두 회차 모두 20/20. 후속 질문("그럼 휴게시간은?") 재작성과 출처 칩도 Gemini로 확인했습니다.

### 로컬에서 확인한 결과 (mock LLM)

| 완료 기준 | 결과 |
|---|---|
| 5개 형식 ready + 뷰어 표시 | 통과 (Playwright로 PDF/DOCX/XLSX 캔버스, HWP/HWPX SVG 확인) |
| 20쪽 PDF 2분 안에 ready | 통과 (약 2초) |
| 평가 20문항 중 16 이상 | **mock으로는 10/20.** 검색 재현율 20/20, 근거 포함 20/20. **Gemini(무료 등급)로는 20/20**(위 표). 실제 Claude 점수는 키를 넣고 재야 합니다 |
| 문서 밖 5문항 "찾지 못했습니다" | 5/5 |
| 사용자 격리 | 25/25 통과 (CSRF·탈퇴, 남의 대화 이름 바꾸기·삭제·다시 만들기 404 포함) |
| 대화 관리 API | 18/18 통과 |
| 문서 삭제·회원 탈퇴 후 데이터 없음 | 26/26 통과 (DB 7개 테이블 0행, 파일 디렉터리 없음, 처리 중 탈퇴 포함) |
| 스캔 PDF OCR 배지, 깨진 파일 failed + 다음 문서 처리 | 통과 |
| 한도 초과 429 | 31번째 질문, 21번째 업로드 429 |

## 스캔 PDF 글자 인식(OCR)

사진·스캔으로 만든 PDF도 검색·요약·질문이 됩니다. 무료 로컬 엔진 **Tesseract 5 + 한국어 학습 데이터**(`tesseract-ocr-kor`)를 쓰며,
외부 API로 보내지 않습니다.

- 어느 쪽을 읽나: PDF(와 DOCX 변환본)에서 추출 글자가 50자 미만이고 그림이 쪽 면적의 절반 이상인 쪽만. 글자가 있는 쪽은 그대로 씁니다.
- 어디서 도나: 업로드 파일을 여는 다른 파서와 같이 **네트워크 없는 변환기 컨테이너**의 하위 프로세스에서, 쪽마다 60초·작업 전체 900초 제한을 받습니다.
- 정확도: 300dpi로 그린 뒤 점 잡음을 미디언 필터로 줄이고 `--psm 6`(한 덩어리 글)으로 읽습니다. 잡음 섞인 샘플에서 기본값 `--psm 3`은 글자 배치를 잘못 잡아 크게 틀렸습니다.
  기호만 남은 잡음 줄은 버립니다. OCR로 읽은 문서에는 **글자 인식(OCR)** 배지와 "틀린 글자가 있을 수 있다"는 안내가 붙습니다.
- 확인: `samples/스캔본_가상.pdf`(기울어짐·점 잡음·JPEG 압축을 넣은 2쪽 가상 안내문)로 단위 테스트(`worker/tests/test_ocr.py`)와
  평가 문항 4개(`eval/questions.json`의 `ocr`)를 두었습니다. Gemini(`gemini-3.5-flash-lite`) 실제 평가에서 **4/4**(OCR 전에는 문서가 검색 대상이 아니라 0/4),
  기존 20문항 20/20, 문서 밖 5/5는 그대로입니다. 2쪽 OCR에 약 5초 걸렸습니다.
- 한계: 손글씨, 복잡한 표·다단 편집은 정확도가 떨어집니다. 사진 파일(JPG·PNG) 업로드는 아직 받지 않습니다.

## 파일 변환 (SPEC 밖, 요청으로 추가)

첫 화면(`/`)에서 **로그인 없이** 파일을 끌어다 놓고 바꿀 형식을 고르면 됩니다. 여러 개를 한 번에 올릴 수 있습니다.
"내 문서"와 "질문"만 로그인(`/login`)이 필요합니다.

- **비회원 구분:** 처음 변환할 때 브라우저에 추측할 수 없는 무작위 쿠키(`docai_guest`, 7일)를 주고, DB·파일 경로에는 그 해시만 둡니다. 비회원은 같은 브라우저에서 자기 변환만 보고 받을 수 있으며, 다른 비회원·회원의 변환은 404입니다.
- **비회원 한도:** `DAILY_GUEST_CONVERSION_LIMIT`(기본 20건/일), 접속 IP 기준입니다(로컬에서도 마찬가지라, 테스트를 여러 번 돌리면 금방 찹니다. 그럴 때는 `docker compose exec db psql -U docai -d docai -c "DELETE FROM guest_usage"`). 웹 컨테이너를 Caddy 없이 인터넷에 직접 열면 `X-Forwarded-For`를 속여 한도를 피할 수 있으니 반드시 Caddy 뒤에 두세요.
- 로그인한 회원의 변환은 회원 한도(`DAILY_CONVERSION_LIMIT`)를 쓰고, 탈퇴하면 함께 지워집니다. 비회원 기록은 로그인해도 계정으로 옮겨지지 않습니다(24시간 뒤 자동 삭제).

| 원본 → | PDF | 워드(DOCX) | 한글(HWPX) | 한글(HWP) |
|---|---|---|---|---|
| 워드(DOCX) | ✅ | — | ✅ PDF 거침 | ✅ PDF 거침 |
| 엑셀(XLSX) | ✅ | — | — | — |
| PDF | — | ✅ | ✅ | ✅ |
| 한글(HWP) | ✅ | ✅ PDF 거침 | ✅ (실패하면 PDF 거침) | — |
| 한글(HWPX) | ✅ | ✅ PDF 거침 | — | ✅ (실패하면 PDF 거침) |

- 변환은 모두 이 서버 안(네트워크가 막힌 `converter` 컨테이너)에서 하고 외부로 보내지 않습니다. 워드·엑셀→PDF와 PDF→워드는 LibreOffice, 한글 읽기·쓰기는 rhwp, 한글→PDF는 rhwp가 그린 쪽 그림(SVG)을 PDF로 묶습니다(글자 선택 가능).
- **품질 한계:** "PDF 거침" 표시와 PDF→워드·한글은 모양을 그대로 옮기는 방식이라, 결과 문서의 글이 글상자로 나뉘어 고치기 불편할 수 있습니다. 화면에도 같은 안내가 나옵니다. 스캔 PDF는 글자 인식(OCR)을 하지 않아 그림으로만 옮겨집니다.
- 하루 변환 한도 `DAILY_CONVERSION_LIMIT`(기본 30건), 파일당 `MAX_UPLOAD_MB`. 원본은 변환이 끝나면 바로 지우고, 결과는 **24시간 뒤 자동 삭제**합니다. 회원 탈퇴 때 함께 지워집니다.

## 화면 편의 기능 (SPEC 밖, 요청으로 추가)

SPEC의 "스펙에 없는 기능은 추가하지 않는다" 원칙과 별개로, 사용자 요청에 따라 아래를 더했습니다. 새 외부 서비스·라이브러리는 없습니다.

| 화면 | 기능 |
|---|---|
| 내 문서 | 카드에 쪽수·크기·올린 날짜, 처리 단계(예: "1/2 화면용 PDF로 바꾸는 중"), 파일별 업로드 진행률 막대, 처음 사용자를 위한 안내 |
| 내 문서 | 파일 이름 찾기, 형식 거르기, 정렬(최근·오래된·이름), 여러 개 골라 한 번에 삭제 |
| 문서 보기 | 쪽 썸네일 목록(보일 때만 그림), 문서 안 찾기와 찾은 곳 강조(▲▼·Enter로 이동, 한글 표 안 글자 포함), 폭 맞춤·확대·축소, ←/→ 쪽 넘기기 |
| 질문 | 대화 이름 바꾸기·삭제, 답 복사, 마지막 답 다시 만들기, 답 안의 표·목록·굵게 표시 |
| 공통 | 글꼴은 프리젠테이션체(Freesentation, SIL OFL 1.1, `web/public/fonts`에 직접 포함해 외부 CDN을 부르지 않음), 지금 메뉴 강조, 형식별 색 배지, 휴대폰 화면 배치(썸네일 숨김, 도구 모음 압축) |

새 API: `PATCH /api/conversations/:id`(`{"title"}`, 100자까지), `DELETE /api/conversations/:id`,
`POST /api/chat`의 `{"conversationId", "regenerate": true}`(마지막 질문으로 다시 답하고 그 답만 바꿈, 질문 한도 1회 사용).
모두 본인 대화가 아니면 404입니다. PDF 찾기는 공백을 무시하고, 쪽 안 위치는 글자 수 비율로 어림하므로 글꼴에 따라 강조가 몇 글자 어긋날 수 있습니다.

## 관련 문서 추천

문서 보기 화면의 요약 아래에 **관련 문서**(내용이 비슷한 내 문서 최대 5개)가 나옵니다. `GET /api/documents/:id/related`.

- 방법: 문서마다 **조각 임베딩의 평균**을 문서 임베딩으로 저장하고(`documents.embedding`, 마이그레이션 `0003`이 기존 문서도 채움),
  코사인 유사도 0.5 이상인 내 문서만 유사도 순으로 보여 줍니다. 추가 모델·LLM 호출이 없습니다.
- SPEC은 "요약 임베딩"을 제안했지만, 샘플로 재 보니 요약은 모든 문서에 같은 회사 이름이 들어가 주제 구분이 약했습니다
  (예산의 1위가 용역계약서, 사업계획서의 1위가 취업규칙). 조각 평균은 예산↔사업계획서 0.81이 1위, 예산↔취업규칙 0.39가 꼴찌였습니다.
  요약이 없는 문서(요약 실패·mock)도 추천됩니다.
- 확인: `node eval/related_test.mjs` 13/13 통과(사본 1위·유사도 1.0, 예산↔사업계획서 서로 1위, 회의록 → 예산·사업계획서, 무관한 취업규칙 제외,
  검색 불가 문서 제외, 다른 사용자 문서 없음, 남의 문서·없는 ID 404, 비로그인 401). 요약 임베딩 방식이었다면 품질 항목 2개가 틀렸습니다.
- 한계: 기준값 0.5는 샘플 6개로 정한 값입니다. 문서가 많아지면 실제 문서로 다시 맞춥니다.

## 회원 탈퇴

상단 **설정** → **회원 탈퇴**에서 "탈퇴"를 입력하고 확인하면, 원본·PDF 변환본(파일 볼륨의 사용자 디렉터리 통째로),
검색 조각·요약, 대화 기록, 사용량 기록, 계정과 Google 로그인 연결이 모두 바로 지워지고 로그아웃됩니다.
같은 기능을 `DELETE /api/account`(본문 `{"confirm":"탈퇴"}`)로도 호출할 수 있습니다.
세션은 JWT라 탈퇴 전에 받은 토큰이 남아 있을 수 있으므로, 모든 API가 매 요청마다 계정이 DB에 있는지 확인해 없으면 401을 돌려줍니다.
처리 중이던 문서가 있으면 워커가 문서·계정이 사라진 것을 보고 자기가 만든 변환본까지 지웁니다.

## 검색 재정렬(리랭킹)

하이브리드 검색(벡터 + 키워드, RRF)이 고른 후보 20개를 **cross-encoder**로 질문과 한 쌍씩 다시 채점해 상위 8개를 LLM에 넘깁니다.
모델은 `BAAI/bge-reranker-v2-m3`(다국어, Apache-2.0)의 int8 ONNX 변환본이고, `embed` 컨테이너가 로컬에서 돌립니다(키·외부 호출 없음, 이미지 약 570MB 증가).
재정렬이 실패하거나 시간(20초)을 넘기면 하이브리드 순서 그대로 씁니다.

`node eval/retrieval_eval.mjs`(LLM 호출 없음) 결과, 샘플 6개 문서:

| 문항 | 재정렬 | @1 | @3 | @5 | @8 | MRR | 검색 시간(4코어, 스레드 2) |
|---|---|---|---|---|---|---|---|
| 기본 20문항 | 끔 | 17/20 | 20/20 | 20/20 | 20/20 | 1.000 | 16ms |
| 기본 20문항 | 켬 | 17/20 | 20/20 | 20/20 | 20/20 | 1.000 | 약 3.1초 |
| 바꿔 말한 20문항 | 끔 | 12/20 | 15/20 | 16/20 | 19/20 | 0.691 | 13ms |
| 바꿔 말한 20문항 | 켬 | **20/20** | **20/20** | **20/20** | **20/20** | **1.000** | 약 3.1초 |
| 바꿔 말한 20문항 | 켬, 후보 12개 | 19/20 | 20/20 | 20/20 | 20/20 | 0.975 | 약 1.6초 |

- 기본 20문항은 질문 낱말이 문서와 거의 같아 이미 상한이라 차이가 작습니다(여러 문서 문항 q18·q20의 정답 순위만 3위→2위).
  "보너스"(문서: 상여금), "회사 컴퓨터를 집에"(노트북 사외 반출)처럼 **문서와 다른 말로 물을 때** 차이가 큽니다(`eval/retrieval_questions.json`).
- 실제 LLM 평가(Gemini `gemini-3.5-flash-lite`, 재정렬 켬): 정답+출처 **20/20**, 문서 밖 **5/5**로 그대로입니다.
- 비용은 지연 시간입니다. 질문마다 약 3초가 늘어납니다. 서버 CPU가 넉넉하면 `RERANK_THREADS`를, 빠른 응답이 중요하면 `RERANK_CANDIDATES=12`를 쓰고,
  끄려면 `RERANK_PROVIDER=off`입니다.
- 바꿔 말한 문항은 이 저장소에서 직접 만든 것이라 실제 사용자 질문보다 쉽거나 어려울 수 있습니다. 실제 질문 기록으로 다시 재는 것이 좋습니다.

## 자체 코드 리뷰에서 고친 것

| 구분 | 문제 | 조치 |
|---|---|---|
| 업로드 파일 격리 | PDF·XLSX·HWPX·HWP 텍스트 추출(pymupdf·openpyxl·XML·OLE 파서)이 네트워크와 DB 권한이 있는 워커 안에서 돌았습니다 | 모두 네트워크 없는 변환기 컨테이너의 하위 프로세스로 옮기고, 작업마다 시간(120초)·메모리(1.5GB) 제한 |
| 업로드 검증 | 압축을 풀면 수 GB가 되는 ZIP(압축 폭탄) DOCX·XLSX·HWPX를 받았습니다 | 압축 해제 크기 합계 1GB 초과면 415 |
| 업로드 검증 | HWP 본문 압축 해제에 상한이 없었습니다 | 구역당 200MB 상한 |
| 업로드 검증 | XML을 기본 파서로 읽었습니다(엔티티 확장 공격) | `defusedxml` 사용(openpyxl도 자동으로 사용) |
| 업로드 검증 | 크기 없는(chunked) 업로드를 메모리에 끝없이 받을 수 있었습니다 | `Content-Length` 없으면 411 |
| 업로드 검증 | 짧게 잘린 HWP 머리글에서 서버 오류(500) | 범위 검사 후 415 |
| 권한 | 탈퇴한 계정의 JWT가 계속 통할 수 있었습니다 | 매 요청 계정 존재 확인 |
| 권한(CSRF) | 쿠키 SameSite=Lax에만 의존했습니다 | 상태를 바꾸는 API는 다른 출처 `Origin`이면 403 |
| 열린 리디렉션 | 로그인 뒤 `?next=/\evil.example`이 외부 주소로 보낼 수 있었습니다 | 사이트 안 경로만 허용 |
| 파일 응답 | 올린 파일을 같은 출처에서 그대로 열었습니다 | `Content-Security-Policy: sandbox`, `nosniff` |
| 입력 제한 | 질문의 문서 지정 목록에 개수 제한이 없었습니다 | 100개 |
| SQL 인젝션 | 점검 결과 없음: web은 모두 postgres.js 태그 템플릿, worker는 psycopg 매개변수 | — |
| 비밀값·본문 로그 | 점검 결과 키·본문을 남기는 로그 없음. 오류 로그는 예외 종류·메시지만 | — |

## 서버 배포 (Caddy + HTTPS)

**새 Ubuntu 서버라면 명령 한 줄로 끝납니다.** Docker 설치, `.env`(비밀값 자동 생성), HTTPS, 점검, 매일 백업까지 한 번에 합니다. 점검·백업·복원·업데이트는 [`docs/deploy.md`](docs/deploy.md)에 정리했습니다.

```bash
git clone https://github.com/monolisa2/doc-viewer-ai.git && cd doc-viewer-ai && sudo ./deploy/install.sh --domain docs.example.com --email admin@example.com
```

아래는 스크립트 없이 손으로 하는 방법입니다.

준비: Ubuntu LTS 서버(4 vCPU, RAM 8GB, 디스크 50GB 이상), Docker, 서버 IP를 가리키는 도메인 A 레코드, 80·443 포트 개방.

1. 저장소를 서버에 받고 `.env`를 만든다(`.env.example` 참고). 운영에서는 다음을 반드시 넣는다.
   - `DOMAIN=docs.example.com`, `ACME_EMAIL=...`
   - `AUTH_SECRET`(새로 생성), `AUTH_GOOGLE_ID/SECRET`, `ANTHROPIC_API_KEY`, `LLM_PROVIDER=anthropic`
   - `POSTGRES_PASSWORD`를 긴 임의 값으로
   - `AUTH_DEV_LOGIN`은 비워 둔다(운영 설정이 어차피 `0`으로 덮어씀)
2. Google 로그인: [docs/google-login.md](docs/google-login.md)를 따라 OAuth 클라이언트를 만들고(`bash deploy/google-oauth.sh show 도메인`이 넣을 값을 모두 보여 줌),
   `bash deploy/google-oauth.sh save`로 `.env`에 넣는다. 띄운 뒤 `bash deploy/google-oauth.sh check 도메인`으로 리디렉션 주소를 확인한다.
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

백업: `dbdata`(Postgres)와 `files`(원본·변환본) 볼륨을 함께 백업해야 합니다. `sudo ./deploy/backup.sh`가 둘을 한 폴더에 담고, `sudo ./deploy/restore.sh latest`로 되돌립니다. 상태 점검은 `sudo ./deploy/healthcheck.sh`입니다([`docs/deploy.md`](docs/deploy.md)).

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

1. **컨테이너 5개.** SPEC의 4개(web, worker, db, 변환) 구성에서, 업로드 파일을 여는 모든 작업(변환과 텍스트 추출)을 네트워크 없는 별도 컨테이너로 떼고(SPEC 주의사항의 "변환기는 네트워크가 막힌 컨테이너"), 키 없이 도는 로컬 임베딩 서비스(`embed`)를 더했습니다.
2. **임베딩 기본값은 로컬 모델**(fastembed, `paraphrase-multilingual-MiniLM-L12-v2`, 384차원). SPEC은 외부 임베딩 API를 상정했지만, 키 없이 돌도록 하라는 요청에 따라 로컬을 기본으로 두고 `openai_compatible` 제공사로 바꿀 수 있게 했습니다.
3. **LLM 기본 모델은 `claude-opus-5-5`**(`LLM_MODEL`로 변경). 답변 effort `medium`, 요약 `low`. 거절 시 서버 측 fallback(`fallbacks: "default"`)을 켜 두었습니다(`LLM_FALLBACKS=off`로 끔).
4. **HWP/HWPX 뷰어는 `@rhwp/core`(WASM)로 브라우저에서 쪽 단위 SVG를 그립니다.** 읽기 전용 뷰어로 충분하다고 보고 편집기(iframe) 대신 코어 라이브러리를 썼습니다. 텍스트 추출도 rhwp를 먼저 써서 쪽 번호를 얻고, 실패하면 HWPX는 XML, HWP는 OLE 본문에서 직접 추출합니다.
5. **DOCX·XLSX는 LibreOffice로 PDF 변환본을 만들어 PDF.js로 보여 줍니다.** XLSX 출처는 시트 이름과, 변환된 PDF에서 그 시트가 시작하는 쪽을 함께 씁니다.
6. **스캔 PDF 판정:** 글자가 거의 없고(50자 미만) 그림이 쪽 절반 이상을 덮는 쪽은 OCR(tesseract, 한국어)로 읽습니다. `OCR_ENABLED=0`이면 예전처럼 쪽당 평균 50자 미만 문서를 검색·요약 불가로 표시합니다(뷰어는 열림).
7. **하루 한도의 "하루"는 `Asia/Seoul` 자정 기준**이며, 형식 거부·용량 초과로 거절된 업로드와 답변 생성 전에 실패한 질문은 한도에서 빼지 않거나 되돌립니다.
8. **실패한 문서의 "다시 시도"** 버튼과 API(`POST /api/documents/:id/retry`)를 두었습니다. 실패 카드의 사용성을 위해 추가했습니다.
9. **개발용 로그인**(`AUTH_DEV_LOGIN=1`)과 **mock LLM**(`LLM_PROVIDER=mock`)은 키 없이 로컬과 자동 테스트를 돌리기 위한 것으로, 운영 설정에서는 꺼집니다.
10. **개인정보 처리방침·이용약관은 초안**(`/privacy`, `/terms`)이며 시작 화면에 링크와 "문서 내용이 외부 LLM API로 전송됨" 안내를 걸었습니다. 법률 검토가 필요합니다.
11. 삭제된 문서를 인용한 과거 답변은 본문은 남기고, 출처 칩을 "삭제된 문서"로 바꿉니다(문서 ID·발췌를 남기지 않음).
12. 로그에는 문서 본문을 남기지 않습니다(오류는 예외 종류만 기록).
13. **회원 탈퇴는 확인 문구("탈퇴") 입력 후 즉시, 되돌릴 수 없게** 지웁니다. 유예 기간이나 복구 기능은 두지 않았습니다. 같은 이메일로 다시 가입하면 빈 새 계정이 됩니다.
14. **답 다시 만들기**는 대화의 마지막 답만 바꾸고(이전 답은 남기지 않음), 질문 한도를 1회 씁니다. 여러 문서 일괄 삭제는 기존 문서 삭제 API를 하나씩 부릅니다.

## 남은 일·한계

- **실제 Claude로 평가하지 못했습니다.** 이 환경에는 API 키가 없어, 가짜 API 서버로 요청 형식(모델, fallback beta, effort, 스트리밍, 구조화 출력, 후속 질문 재작성)과 응답 처리만 확인했습니다. 키를 넣고 `node eval/run_eval.mjs`로 16/20 기준을 확인해야 합니다.
- **Google 로그인은 리디렉션까지만 확인했습니다**(실제 OAuth 클라이언트 없이 `accounts.google.com`으로 302). 실제 클라이언트로 로그인해 봐야 합니다.
- **실제 서버 배포는 하지 않았습니다.** Caddy 설정은 검증(`caddy validate`)했고, 로컬 HTTPS(`localhost` 내부 인증서)로 로그인·업로드·SSE 스트리밍·55MB 제한을 확인했습니다.
- 개발 로그인(`AUTH_DEV_LOGIN=1`)은 비밀번호가 없으므로 공개된 서버에서는 절대 켜지 않습니다(운영 설정이 강제로 끔).
- 실패한 문서의 "다시 시도"는 하루 업로드 한도를 쓰지 않습니다. 남용이 보이면 한도에 넣는 것을 검토합니다.
- 백업 파일(`pg_dump`, 볼륨 백업)에 남은 탈퇴 회원 데이터는 이 기능으로 지워지지 않습니다. 백업 보관 기간을 개인정보 처리방침에 적어야 합니다.
- rhwp는 개발이 빠른 프로젝트라 표·개체가 복잡한 한글 문서는 원본과 다르게 보일 수 있습니다.

## 모아 허브 (내 기기끼리 잇기)
나만 쓰는 작은 서버(`hub/`, Cloudflare Workers)에 한 번 로그인하면 키 없이 AI를 쓰고, 전화기와 여러 PC의 메모·녹음·회의록이 자동으로 맞춰집니다. 전화기에서 녹음한 회의는 허브가 받아쓰고(Whisper) 회의록까지 만들어 PC로 보냅니다. 자세한 것은 [hub/README.md](hub/README.md).

### 안드로이드 앱

전화기 화면을 앱으로 감싼 것입니다. 화면이 꺼져도 녹음하고, 아이콘을 길게 눌러 바로 녹음합니다. 자세한 것은 [android/README.md](android/README.md).

녹음 시간 한도는 따로 없습니다(전화기 저장 공간만큼, 한 시간에 약 29MB). 녹음은 AAC(ADTS)로 써서 앱이 녹음 중에 꺼져도 그때까지의 소리가 남고, 다음에 앱을 열면 '살린 녹음' 메모로 만듭니다. 허브 받아쓰기는 녹음을 5분씩 풀어 25초 조각으로 보내므로 몇 시간짜리도 전화기 메모리가 일정합니다(3시간 녹음으로 시험). 다만 Cloudflare 무료 AI 몫이 하루 정해져 있어(받아쓰기로 3시간 남짓, AI 요약·답과 같이 씀) 그 이상은 다음 날 이어 하거나 '전화기 안에서 받아쓰기'를 씁니다.
