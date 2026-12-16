# 서버 배포 · 점검 · 백업

새 Ubuntu 서버에 명령 한 줄로 설치하고, 상태를 점검하고, 매일 백업하는 방법입니다.
스크립트는 모두 `deploy/` 폴더에 있습니다.

| 스크립트 | 하는 일 |
|---|---|
| `deploy/install.sh` | Docker 설치 → `.env` 생성(비밀값 자동 생성) → 빌드·실행(HTTPS) → 점검 → cron 등록. 다시 실행하면 업데이트 |
| `deploy/healthcheck.sh` | 컨테이너·앱·외부 HTTPS·인증서 만료·처리 대기열·디스크·최근 백업 점검. 문제가 있으면 종료 코드 1 |
| `deploy/backup.sh` | DB(`pg_dump`)와 업로드 파일(`files` 볼륨)을 한 폴더에 백업, 14일 지난 것 정리 |
| `deploy/restore.sh` | 백업 폴더로 DB와 파일을 되돌림(되돌리기 전 지금 상태를 자동 백업) |

## 1. 준비

- **서버**: Ubuntu 22.04 또는 24.04, 4 vCPU · RAM 8GB · 디스크 50GB 이상 권장
  (RAM이 8GB보다 작으면 설치 스크립트가 스왑 4GB를 만듭니다. 4GB 서버에서도 돌지만 문서 변환이 느립니다.)
- **도메인**: `docs.example.com` 같은 도메인의 **A 레코드**를 서버의 공인 IP로 설정
- **포트**: 클라우드 보안 그룹(방화벽)에서 **22, 80, 443**(443은 TCP·UDP)을 연다.
  서버 안의 `ufw`가 켜져 있으면 스크립트가 알아서 엽니다.
- **LLM 키**: 기본은 Gemini 무료 등급입니다. <https://aistudio.google.com/apikey> 에서 결제 등록 없이 발급합니다.
  Claude를 쓰려면 `--llm anthropic` 옵션을 붙이고 Anthropic 키를 넣습니다.

## 2. 설치 (명령 한 줄)

서버에 SSH로 접속해서 실행합니다. 도메인과 이메일만 바꾸면 됩니다.
이메일은 Let's Encrypt 인증서 알림을 받는 주소입니다.

```bash
git clone https://github.com/monolisa2/doc-viewer-ai.git && cd doc-viewer-ai && sudo ./deploy/install.sh --domain docs.example.com --email admin@example.com
```

> 저장소가 비공개라면 `git clone` 할 때 GitHub 로그인이 필요합니다. 개인 액세스 토큰(읽기 권한) 또는 서버용 Deploy key를 쓰세요.

진행 순서:

1. Docker(공식 apt 저장소)를 설치합니다. 이미 있으면 건너뜁니다.
2. `.env`를 만듭니다.
   - `AUTH_SECRET`, `POSTGRES_PASSWORD`는 임의 값으로 **자동 생성**하고, 화면에 출력하지 않습니다.
   - 파일 권한은 600입니다.
   - `DOMAIN`, `ACME_EMAIL`, `AUTH_URL=https://도메인`, `LLM_PROVIDER`를 채웁니다.
   - 개발용 로그인(`AUTH_DEV_LOGIN`)은 끕니다.
3. LLM 키를 묻습니다. 입력한 글자는 화면에 보이지 않습니다. Enter로 건너뛰고 나중에 `.env`에 넣어도 됩니다.
4. 빌드하고 실행합니다. 처음에는 10~20분 걸립니다(LibreOffice, 임베딩 모델 내려받기).
   - 앞에 Caddy가 붙어 HTTPS 인증서를 자동으로 발급·갱신합니다.
5. `healthcheck.sh --wait 600`으로 모두 정상이 될 때까지 기다립니다.
6. cron을 등록합니다(`/etc/cron.d/docai`).
   - 매일 03:17에 백업합니다.
   - 10분마다 점검합니다. 문제가 있을 때만 `/var/log/docai-health.log`에 남깁니다.

옵션:

| 옵션 | 뜻 |
|---|---|
| `--llm gemini\|anthropic` | 요약·답변 공급자(기본 `gemini`, 모델 기본값 `gemini-3.5-flash-lite`) |
| `--no-cron` | 백업·점검 cron을 등록하지 않음 |
| `--skip-dns-check` | 도메인이 이 서버를 가리키는지 확인하지 않음 |
| `--env-only` | `.env`만 만들고 끝냄 |

키를 프롬프트 대신 넘길 수도 있습니다. 앞에 공백을 하나 두면 bash 기본 설정에서 셸 기록에 남지 않습니다.

```bash
 sudo GEMINI_API_KEY='여기에-키' ./deploy/install.sh --domain docs.example.com --email admin@example.com
```

## 3. Google 로그인 켜기

설치 직후에는 Google 클라이언트가 없어 로그인할 수 없습니다. 스크립트 마지막에 안내가 나옵니다.

1. Google Cloud 콘솔에서 OAuth 클라이언트(웹 애플리케이션)를 만듭니다.
   - 승인된 리디렉션 URI: `https://도메인/api/auth/callback/google`
   - 자세한 단계는 `docs/google-login.md`에 있습니다.
2. `.env`의 `AUTH_GOOGLE_ID`, `AUTH_GOOGLE_SECRET`을 채웁니다.
3. `sudo ./deploy/install.sh`를 다시 실행합니다. 옵션 없이 실행해도 `.env`의 값을 그대로 씁니다.

## 4. 점검

```bash
sudo ./deploy/healthcheck.sh
```

정상일 때 출력 예:

```
정상 컨테이너 db
정상 컨테이너 embed
정상 컨테이너 converter
정상 컨테이너 worker
정상 컨테이너 web
정상 컨테이너 caddy
정상 앱 /api/health ({"ok":true,"db":true,"migrations":1})
정상 외부 접속 https://docs.example.com/api/health
정상 인증서 만료까지 89일
정상 문서 처리 대기열
정상 디스크 사용 27%
정상 마지막 백업 3시간 전
결과: 정상 (주의 0건)
```

| 항목 | 실패·주의 기준 |
|---|---|
| 컨테이너 | 멈춤, `unhealthy`, 시작 중 |
| 앱 `/api/health` | web 컨테이너 안에서 불러 DB 연결 확인 |
| 외부 접속 | `https://도메인/api/health`가 200이 아님(DNS·포트·Caddy 문제) |
| 인증서 | 만료 7일 전이면 실패, 20일 전이면 주의 |
| 문서 처리 대기열 | 대기·처리 중으로 30분 넘게 멈춘 문서가 있음(worker 문제) |
| 디스크 | 85% 이상 주의, 95% 이상 실패 |
| 백업 | 마지막 백업이 48시간 넘음(주의) |

- `--quiet`를 붙이면 문제가 있을 때만 출력합니다. cron이 이 방식을 씁니다.
- 실패가 있으면 종료 코드가 1이므로 외부 모니터링에 연결할 수 있습니다.
- 바깥에서 무료로 감시하려면 UptimeRobot 같은 서비스에 `https://도메인/api/health`를 등록합니다. 이 주소는 로그인이 필요 없고 개인 정보를 내보내지 않습니다.

## 5. 백업과 복원

### 백업

```bash
sudo ./deploy/backup.sh
```

- `/var/backups/docai/<날짜-시각>/` 폴더 하나에 다음이 들어갑니다.
  - `db.dump`(pg_dump custom 형식)
  - `files.tar.gz`(원본·변환본)
  - `manifest.txt`(문서 수, 마이그레이션, 임베딩 모델, 커밋)
  - `SHA256SUMS`
- 서비스를 멈추지 않습니다. 폴더 권한은 root만 읽을 수 있게(700) 둡니다.
- 14일 지난 백업은 지웁니다. `KEEP_DAYS=30`으로 기간을 바꿉니다.
- 저장 위치는 `--dir /mnt/backup` 또는 `BACKUP_DIR=...`로 바꿉니다.
- **서버가 통째로 사라질 때를 대비해 다른 곳에도 복사하세요.**
  - `BACKUP_RSYNC_TARGET=user@백업서버:/backups/docai`를 지정하면 백업이 끝난 뒤 rsync로 복사합니다.
  - cron에서 쓰려면 `/etc/cron.d/docai`의 백업 줄 앞에 이 변수를 붙입니다.
- `.env`(키·비밀번호)는 백업에 넣지 않습니다. 비밀번호 관리자 같은 안전한 곳에 따로 보관하세요.

### 복원

```bash
sudo ./deploy/restore.sh latest                                # 가장 최근 백업으로
sudo ./deploy/restore.sh /var/backups/docai/20261216-031700    # 특정 시점으로
```

1. 검증값(`SHA256SUMS`)을 확인합니다.
2. `restore`를 입력하면 진행합니다.
3. 지금 상태를 `pre-restore-…` 폴더로 먼저 백업합니다.
4. web·worker를 멈춥니다.
5. DB를 지우고 덤프로 다시 만듭니다. 업로드 파일도 백업으로 바꿉니다.
6. 다시 시작한 뒤 점검합니다.

**새 서버로 옮기기**

1. 새 서버에서 `install.sh`를 실행합니다.
2. 옛 서버의 백업 폴더를 복사해 옵니다(`scp -r`).
3. `sudo ./deploy/restore.sh 복사한폴더`를 실행합니다.
4. DNS를 새 서버 IP로 바꿉니다.

`.env`의 `EMBEDDING_MODEL`은 옛 서버와 같아야 합니다. 다르면 복원 스크립트가 경고합니다.

## 6. 업데이트

```bash
cd doc-viewer-ai && git pull && sudo ./deploy/install.sh
```

다시 실행하면 다음 순서로 진행합니다.

1. `.env`는 그대로 둡니다. 이미 있는 비밀번호와 키는 바꾸지 않습니다.
2. **먼저 백업**합니다.
3. 새로 빌드합니다. DB 마이그레이션은 web이 시작할 때 적용합니다.
4. 점검합니다.

## 7. 문제가 생겼을 때

| 증상 | 확인 |
|---|---|
| 외부 접속 실패, 인증서 없음 | `docker compose logs caddy --tail 50`. A 레코드가 서버 IP인지, 80·443이 열려 있는지 확인. Let's Encrypt는 실패가 잦으면 한 시간 정도 막으므로 원인을 고친 뒤 기다립니다 |
| 문서가 계속 "처리 중" | `docker compose logs worker --tail 100`. LLM 키가 비었거나 무료 한도를 넘었는지 확인 |
| 로그인 화면에서 오류 | `docs/google-login.md`의 문제 해결 표 |
| 디스크 부족 | `docker system df`, `docker image prune -f`(쓰지 않는 옛 이미지 삭제), 백업 보관 기간 줄이기 |

`docker compose` 명령은 운영 설정 파일을 함께 줘야 합니다.

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml logs worker --tail 100
```

## 시험한 것

다음은 이 저장소의 개발 환경에서 실제로 돌려 본 결과입니다.

- **실제 운영 구성으로 설치**: 도메인 대신 `localhost`를 써서 Caddy 자체 서명 HTTPS로 설치했습니다. 이미지 빌드부터 점검 "결과: 정상"까지 통과했습니다.
- **Docker 안 문서 처리**: 샘플 PDF·HWP·XLSX를 넣어 변환, 임베딩, Gemini 요약까지 `ready`가 됐습니다.
- **백업 → 데이터 삭제 → 복원**:
  - 문서 3건이 되돌아왔고, 검색 조각 34개와 임베딩 34개가 모두 복원됐습니다.
  - 업로드 파일 4개는 sha256이 백업 전과 같았습니다.
  - 삭제 뒤 넣어 둔 잡파일은 지워졌습니다.
  - 복원 전 자동 백업도 만들어졌습니다.
- **점검 스크립트**: worker를 멈추면 "실패 컨테이너 worker: exited"를 출력하고 종료 코드 1을 냈습니다. 다시 켜면 0이었습니다.
- **다시 실행(업데이트)**: 먼저 백업하고, `.env`는 바이트 단위로 그대로였습니다.
- **새 Ubuntu 22.04·24.04 컨테이너**: Docker 설치와 `.env` 생성(권한 600)까지 통과했습니다. 컨테이너 안에는 Docker 데몬이 없어 실행 단계는 시험하지 못했습니다.
- **비밀값**: 설치 로그 어디에도 키 값이 나오지 않았습니다.
