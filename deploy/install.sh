#!/usr/bin/env bash
# 새 Ubuntu 서버(22.04·24.04)에 한 번에 설치·배포한다. 다시 실행하면 업데이트(설정은 그대로, 먼저 백업).
#
#   sudo ./deploy/install.sh --domain docs.example.com --email admin@example.com
#
# 하는 일: Docker 설치 → 방화벽(ufw 켜져 있으면 22·80·443 열기) → 메모리 8GB 미만이면 스왑 4GB
#          → .env 생성(AUTH_SECRET·DB 비밀번호 자동 생성, 화면에 출력하지 않음) → LLM 키 입력(숨김)
#          → 빌드·실행(Caddy HTTPS 포함) → 상태 점검 → 매일 백업·10분마다 점검 cron 등록
# 옵션:
#   --llm gemini|anthropic   요약·답변 공급자(기본 gemini: 무료 등급, 결제 등록 불필요)
#   --no-cron                cron(백업·점검) 등록 안 함
#   --skip-dns-check         도메인이 이 서버를 가리키는지 확인하지 않음
#   --env-only               .env 만 만들고 끝냄(Docker 설치·실행 안 함)
# 키를 프롬프트 대신 넘기려면: sudo GEMINI_API_KEY=... ./deploy/install.sh ...  (셸 기록에 남지 않게 주의)
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

DOMAIN_ARG=""; EMAIL_ARG=""; LLM_ARG=""; CRON=1; DNS_CHECK=1; ENV_ONLY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --domain) DOMAIN_ARG="${2:?--domain 뒤에 도메인을 적으세요}"; shift ;;
    --email) EMAIL_ARG="${2:?--email 뒤에 이메일을 적으세요}"; shift ;;
    --llm) LLM_ARG="${2:?--llm 뒤에 gemini 또는 anthropic}"; shift ;;
    --no-cron) CRON=0 ;;
    --skip-dns-check) DNS_CHECK=0 ;;
    --env-only) ENV_ONLY=1 ;;
    -h|--help) sed -n '2,16p' "$0"; exit 0 ;;
    *) die "알 수 없는 옵션: $1 (--help 참고)" ;;
  esac
  shift
done

[ "$(id -u)" -eq 0 ] || die "root 권한이 필요합니다: sudo $0 $*"
cd "$ROOT"

# 처음 설치인지(= .env 없음) 다시 실행인지
FIRST=1; [ -f "$ENV_FILE" ] && FIRST=0
DOMAIN="${DOMAIN_ARG:-$(env_get DOMAIN)}"
EMAIL="${EMAIL_ARG:-$(env_get ACME_EMAIL)}"
[ -n "$DOMAIN" ] || die "--domain 이 필요합니다. 예: --domain docs.example.com"
[ -n "$EMAIL" ] || die "--email 이 필요합니다(인증서 만료 알림을 받을 주소). 예: --email admin@example.com"
if ! [[ "$DOMAIN" =~ ^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$ || "$DOMAIN" = "localhost" ]]; then
  die "도메인 형식이 아닙니다: $DOMAIN (https:// 와 / 없이 소문자로)"
fi
[[ "$EMAIL" =~ ^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$ ]] || die "이메일 형식이 아닙니다: $EMAIL"
LLM="${LLM_ARG:-$(env_get LLM_PROVIDER)}"
# 처음 설치(.env.example 기본값은 anthropic)나 값이 없으면 무료 등급이 있는 gemini
if [ -z "$LLM_ARG" ] && { [ -z "$LLM" ] || [ "$FIRST" -eq 1 ]; }; then LLM=gemini; fi
case "$LLM" in gemini|anthropic) ;; *) die "--llm 은 gemini 또는 anthropic 입니다(지금: $LLM)" ;; esac

if [ -r /etc/os-release ]; then . /etc/os-release; fi
if [ "${ID:-}" != "ubuntu" ]; then warn "Ubuntu 기준 스크립트입니다(지금: ${PRETTY_NAME:-알 수 없음}). 계속 진행합니다."; fi

# ── 1. 기본 패키지·Docker ─────────────────────────────────────────────
install_docker() {
  step "Docker 설치 (공식 apt 저장소)"
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq ca-certificates curl gnupg openssl git > /dev/null
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME:-noble} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -qq
  apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin > /dev/null
  systemctl enable --now docker > /dev/null 2>&1 || true
}

if [ "$ENV_ONLY" -eq 0 ]; then
  if docker compose version > /dev/null 2>&1; then
    step "Docker: 이미 설치됨 ($(docker --version | cut -d, -f1))"
  else
    install_docker
    docker compose version > /dev/null 2>&1 || die "Docker 설치에 실패했습니다."
    info "$(docker --version | cut -d, -f1)"
  fi
  for c in openssl curl flock; do command -v "$c" > /dev/null || die "$c 이(가) 없습니다: apt-get install -y $c"; done

  # ── 2. 방화벽·스왑 ───────────────────────────────────────────────────
  if command -v ufw > /dev/null && ufw status 2>/dev/null | grep -q "Status: active"; then
    step "방화벽(ufw): SSH·80·443 열기"
    ufw allow OpenSSH > /dev/null; ufw allow 80/tcp > /dev/null; ufw allow 443/tcp > /dev/null; ufw allow 443/udp > /dev/null
  fi
  mem_mb=$(awk '/MemTotal/ { print int($2 / 1024) }' /proc/meminfo)
  if [ "$mem_mb" -lt 7500 ] && [ -z "$(swapon --noheadings 2>/dev/null)" ] && [ ! -e /swapfile ]; then
    step "메모리 ${mem_mb}MB: 스왑 4GB 만들기(문서 변환·임베딩 때 메모리 부족 방지)"
    fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile > /dev/null && swapon /swapfile
    grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
  fi
fi

# ── 3. .env ─────────────────────────────────────────────────────────
step ".env 설정"
if [ "$FIRST" -eq 1 ]; then
  cp "$ROOT/.env.example" "$ENV_FILE"
  info ".env.example 을 복사해 새로 만듦"
fi
chmod 600 "$ENV_FILE"

db_volume_exists() { docker volume inspect docai_dbdata > /dev/null 2>&1; }
rand_hex() { openssl rand -hex "$1"; }

if [ -z "$(env_get AUTH_SECRET)" ]; then env_set AUTH_SECRET "$(rand_hex 32)"; info "AUTH_SECRET: 새로 생성"; fi
pg="$(env_get POSTGRES_PASSWORD)"
if [ -z "$pg" ] || [ "$pg" = "change-me" ] || [ "$pg" = "docai" ]; then
  if [ "$ENV_ONLY" -eq 0 ] && db_volume_exists; then
    warn "POSTGRES_PASSWORD 가 기본값인데 DB가 이미 만들어져 있어 바꾸지 않습니다(바꾸면 DB에 접속할 수 없음)."
  else
    env_set POSTGRES_PASSWORD "$(rand_hex 24)"; info "POSTGRES_PASSWORD: 새로 생성"
  fi
fi
unset pg
env_set DOMAIN "$DOMAIN"
env_set ACME_EMAIL "$EMAIL"
env_set AUTH_URL "https://$DOMAIN"
env_set AUTH_DEV_LOGIN ""
env_set LLM_PROVIDER "$LLM"
info "DOMAIN=$DOMAIN, ACME_EMAIL=$EMAIL, AUTH_URL=https://$DOMAIN, LLM_PROVIDER=$LLM"

# LLM 키: 이미 있으면 그대로. 없으면 환경 변수 → 숨김 입력 순서. 값은 출력하지 않는다.
key_name=GEMINI_API_KEY; [ "$LLM" = anthropic ] && key_name=ANTHROPIC_API_KEY
if [ -n "$(env_get "$key_name")" ]; then
  info "$key_name: 이미 있음"
elif [ -n "${!key_name:-}" ]; then
  env_set "$key_name" "${!key_name}"; info "$key_name: 환경 변수에서 저장"
elif [ -t 0 ]; then
  if [ "$LLM" = gemini ]; then
    echo "    Gemini API 키(https://aistudio.google.com/apikey 에서 무료 발급, 결제 등록 불필요)"
  else
    echo "    Anthropic API 키(https://console.anthropic.com)"
  fi
  read -r -s -p "    $key_name (입력이 보이지 않음, 건너뛰려면 Enter): " key_val; echo
  if [ -n "$key_val" ]; then env_set "$key_name" "$key_val"; info "$key_name: 저장"; fi
  unset key_val
fi
[ -n "$(env_get "$key_name")" ] || warn "$key_name 가 비어 있습니다. 요약·답변이 실패합니다. .env 에 넣고 이 스크립트를 다시 실행하세요."
if [ "$LLM" = gemini ] && [ -z "$(env_get LLM_MODEL)" ]; then
  info "LLM_MODEL 비어 있음 → gemini-3.5-flash-lite(무료 한도가 가장 넉넉한 모델)"
fi

GOOGLE_READY=1
if [ -z "$(env_get AUTH_GOOGLE_ID)" ] || [ -z "$(env_get AUTH_GOOGLE_SECRET)" ]; then
  GOOGLE_READY=0
  warn "AUTH_GOOGLE_ID/SECRET 이 비어 있어 아직 로그인할 수 없습니다. 아래 '다음 할 일'을 보세요."
fi
chmod 600 "$ENV_FILE"

if [ "$ENV_ONLY" -eq 1 ]; then step ".env 만 만들고 끝냈습니다($ENV_FILE)."; exit 0; fi

# ── 4. DNS 확인 ─────────────────────────────────────────────────────
if [ "$DNS_CHECK" -eq 1 ] && [ "$DOMAIN" != "localhost" ]; then
  step "DNS 확인: $DOMAIN"
  resolved="$(getent ahostsv4 "$DOMAIN" | awk '{ print $1 }' | sort -u | tr '\n' ' ')"
  local_ips="$(hostname -I 2>/dev/null || true)"
  if [ -z "$resolved" ]; then
    warn "$DOMAIN 의 A 레코드가 아직 없습니다. DNS에 이 서버의 공인 IP를 넣어야 HTTPS 인증서가 발급됩니다."
  else
    match=0
    for ip in $resolved; do [[ " $local_ips " == *" $ip "* ]] && match=1; done
    if [ "$match" -eq 1 ]; then info "$DOMAIN → $resolved(이 서버)"
    else info "$DOMAIN → $resolved (클라우드는 공인 IP가 서버 안에 안 보일 수 있음: 콘솔의 공인 IP와 같은지 확인)"; fi
  fi
fi

# ── 5. 업데이트라면 먼저 백업 ────────────────────────────────────────
if [ "$FIRST" -eq 0 ] && compose ps --status running --services 2>/dev/null | grep -qx db \
   && compose ps --status running --services 2>/dev/null | grep -qx worker; then
  step "업데이트 전 백업"
  "$ROOT/deploy/backup.sh" | sed 's/^/    /' || warn "백업에 실패했습니다. 계속 진행합니다."
fi

# ── 6. 빌드·실행 ────────────────────────────────────────────────────
step "빌드·실행 (처음에는 10~20분: LibreOffice, 임베딩 모델 내려받기)"
compose up -d --build --remove-orphans
step "상태 점검(모두 정상이 될 때까지 최대 10분)"
if ! "$ROOT/deploy/healthcheck.sh" --wait 600; then
  warn "점검에 실패한 항목이 있습니다. 로그: docker compose logs --tail 100 <서비스>"
  HEALTH_OK=0
else
  HEALTH_OK=1
fi

# ── 7. cron ─────────────────────────────────────────────────────────
if [ "$CRON" -eq 1 ]; then
  step "cron 등록: 매일 03:17 백업, 10분마다 점검(문제가 있을 때만 /var/log/docai-health.log 에 기록)"
  cat > /etc/cron.d/docai <<EOF
# docai — deploy/install.sh 가 만든 파일. 지우면 자동 백업·점검이 멈춘다.
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
17 3 * * * root $ROOT/deploy/backup.sh >> /var/log/docai-backup.log 2>&1
*/10 * * * * root $ROOT/deploy/healthcheck.sh --quiet >> /var/log/docai-health.log 2>&1
EOF
  chmod 644 /etc/cron.d/docai
fi

# ── 8. 안내 ─────────────────────────────────────────────────────────
step "끝"
echo "    주소: https://$DOMAIN"
echo "    점검: sudo $ROOT/deploy/healthcheck.sh"
echo "    백업: sudo $ROOT/deploy/backup.sh   (저장 위치 $BACKUP_DIR)"
echo "    업데이트: cd $ROOT && git pull && sudo ./deploy/install.sh"
if [ "$GOOGLE_READY" -eq 0 ]; then
  echo
  echo "    다음 할 일 — Google 로그인 켜기(docs/google-login.md):"
  echo "      1) Google Cloud 콘솔에서 OAuth 클라이언트를 만들고 리디렉션 URI에 https://$DOMAIN/api/auth/callback/google 을 넣는다"
  echo "      2) .env 의 AUTH_GOOGLE_ID, AUTH_GOOGLE_SECRET 을 채운다"
  echo "      3) sudo ./deploy/install.sh 를 다시 실행한다"
fi
[ "$HEALTH_OK" -eq 1 ]
