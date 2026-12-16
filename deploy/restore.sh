#!/usr/bin/env bash
# backup.sh 로 만든 백업으로 DB와 업로드 파일을 되돌린다. 지금 데이터는 지워진다.
#   sudo ./deploy/restore.sh /var/backups/docai/20261216-031700
#   sudo ./deploy/restore.sh latest            가장 최근 백업
#   --yes                  확인 질문 없이 진행
#   --no-safety-backup     복원 직전 자동 백업(pre-restore-*)을 건너뜀
# 새 서버로 옮길 때: 새 서버에서 install.sh 를 먼저 돌린 뒤, 백업 폴더를 복사해 와서 이 스크립트를 실행한다.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

SRC=""; YES=0; SAFETY=1
while [ $# -gt 0 ]; do
  case "$1" in
    --yes|-y) YES=1 ;;
    --no-safety-backup) SAFETY=0 ;;
    -h|--help) sed -n '2,7p' "$0"; exit 0 ;;
    -*) die "알 수 없는 옵션: $1" ;;
    *) SRC="$1" ;;
  esac
  shift
done
[ -n "$SRC" ] || die "백업 폴더를 지정하세요. 예: $0 latest"
if [ "$SRC" = "latest" ]; then
  SRC="$(find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name '20*' ! -name '*.tmp' 2>/dev/null | sort | tail -n 1)"
  [ -n "$SRC" ] || die "$BACKUP_DIR 에 백업이 없습니다."
fi
SRC="$(cd "$SRC" && pwd)" || die "폴더가 없습니다: $SRC"
[ -f "$ENV_FILE" ] || die ".env 가 없습니다. 새 서버라면 install.sh 를 먼저 실행하세요."

step "백업 확인: $SRC"
for f in db.dump files.tar.gz SHA256SUMS; do [ -f "$SRC/$f" ] || die "$f 가 없습니다."; done
(cd "$SRC" && sha256sum -c --quiet SHA256SUMS) || die "검증값이 맞지 않습니다(파일이 손상됨)."
[ -f "$SRC/manifest.txt" ] && sed 's/^/    /' "$SRC/manifest.txt"
model_then="$(grep '^embedding_model=' "$SRC/manifest.txt" 2>/dev/null | cut -d= -f2- || true)"
model_now="$(env_get EMBEDDING_MODEL)"
if [ -n "$model_then" ] && [ -n "$model_now" ] && [ "$model_then" != "$model_now" ]; then
  warn "백업 당시 임베딩 모델($model_then)과 지금 .env 의 모델($model_now)이 다릅니다. 검색이 맞지 않을 수 있습니다."
fi

if [ "$YES" -ne 1 ]; then
  echo
  echo "지금 서버의 문서·대화·계정 데이터가 모두 위 백업 시점으로 바뀝니다."
  read -r -p "계속하려면 restore 를 입력하세요: " answer
  [ "$answer" = "restore" ] || die "취소했습니다."
fi

step "필요한 컨테이너 띄우기(db, worker)"
compose up -d db worker > /dev/null
for _ in $(seq 1 60); do
  compose exec -T db sh -c 'pg_isready -q -U "$POSTGRES_USER"' 2>/dev/null && break
  sleep 2
done

if [ "$SAFETY" -eq 1 ]; then
  step "복원 전에 지금 상태를 백업"
  "$ROOT/deploy/backup.sh" --name "pre-restore-$(date +%Y%m%d-%H%M%S)" | sed 's/^/    /'
fi

step "앱 멈추기(web, worker)"
compose stop web worker > /dev/null

step "DB 되돌리기"
compose exec -T db sh -c '
  set -e
  psql -X -q -U "$POSTGRES_USER" -d postgres -v ON_ERROR_STOP=1 \
    -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '"'"'$POSTGRES_DB'"'"' AND pid <> pg_backend_pid()" > /dev/null
  dropdb -U "$POSTGRES_USER" --if-exists "$POSTGRES_DB"
  createdb -U "$POSTGRES_USER" -O "$POSTGRES_USER" "$POSTGRES_DB"
'
compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --exit-on-error' < "$SRC/db.dump"
info "문서 $(db_query 'SELECT count(*) FROM documents')건, 사용자 $(db_query 'SELECT count(*) FROM users')명"

step "업로드 파일 되돌리기"
compose run --rm --no-deps -T --entrypoint sh worker -c \
  'find /data/files -mindepth 1 -delete && tar -C /data -xzf - && find /data/files -type f | wc -l' < "$SRC/files.tar.gz" \
  | sed 's/^/    파일 /; s/$/개/'

step "다시 시작"
compose up -d > /dev/null
"$ROOT/deploy/healthcheck.sh" --wait 300 || die "복원은 끝났지만 점검에서 실패가 있습니다. 위 내용을 확인하세요."
step "복원 완료"
