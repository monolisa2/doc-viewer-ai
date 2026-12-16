# shellcheck shell=bash
# deploy/*.sh 가 함께 쓰는 함수. 직접 실행하지 않고 source 한다.
# 비밀값(.env 의 키·비밀번호)은 어떤 함수도 화면에 출력하지 않는다.

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="$ROOT/.env"

# shellcheck disable=SC2034  # C_DIM 은 healthcheck.sh 에서 쓴다
if [ -t 1 ]; then
  C_OK=$'\e[32m'; C_WARN=$'\e[33m'; C_ERR=$'\e[31m'; C_DIM=$'\e[2m'; C_END=$'\e[0m'
else
  C_OK=""; C_WARN=""; C_ERR=""; C_DIM=""; C_END=""
fi

step() { printf '\n%s==>%s %s\n' "$C_OK" "$C_END" "$*"; }
info() { printf '    %s\n' "$*"; }
warn() { printf '%s주의%s %s\n' "$C_WARN" "$C_END" "$*" >&2; }
die()  { printf '%s오류%s %s\n' "$C_ERR" "$C_END" "$*" >&2; exit 1; }

# .env 에서 값 하나를 읽는다(없으면 빈 문자열). 따옴표는 벗긴다.
env_get() {
  [ -f "$ENV_FILE" ] || { echo ""; return; }
  local line
  line="$(grep -E "^[[:space:]]*$1=" "$ENV_FILE" | tail -n 1 || true)"
  line="${line#*=}"
  line="${line%\"}"; line="${line#\"}"
  line="${line%\'}"; line="${line#\'}"
  printf '%s' "$line"
}

# .env 의 KEY 를 VALUE 로 바꾸거나(주석 처리된 줄 포함) 끝에 붙인다. 값은 출력하지 않는다.
env_set() {
  local key="$1" val="$2" tmp
  tmp="$(mktemp "$ROOT/.env.XXXXXX")"
  KEY="$key" VAL="$val" awk '
    BEGIN { k = ENVIRON["KEY"]; v = ENVIRON["VAL"]; done = 0 }
    {
      if (!done && ($0 ~ "^[[:space:]]*" k "=" || $0 ~ "^#[[:space:]]*" k "=")) { print k "=" v; done = 1; next }
      if ($0 ~ "^[[:space:]]*" k "=") next   # 같은 키가 여러 줄이면 첫 줄만 남긴다
      print
    }
    END { if (!done) print k "=" v }
  ' "$ENV_FILE" > "$tmp"
  chmod 600 "$tmp"
  mv "$tmp" "$ENV_FILE"
}

# 운영(DOMAIN 있음)이면 Caddy 설정을 덧씌운다. 모든 스크립트가 같은 파일 조합을 쓴다.
compose() {
  local files=(-f "$ROOT/docker-compose.yml")
  if [ -n "$(env_get DOMAIN)" ]; then files+=(-f "$ROOT/docker-compose.prod.yml"); fi
  docker compose --project-directory "$ROOT" "${files[@]}" "$@"
}

is_prod() { [ -n "$(env_get DOMAIN)" ]; }

# db 컨테이너 안의 psql 로 한 줄 결과를 얻는다(DB 계정은 컨테이너 환경 변수에서 읽음).
db_query() {
  compose exec -T db sh -c 'psql -X -q -At -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "$1"' _ "$1"
}

BACKUP_DIR="${BACKUP_DIR:-/var/backups/docai}"
