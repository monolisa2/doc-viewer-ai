#!/usr/bin/env bash
# DB(pg_dump)와 업로드 파일(files 볼륨)을 함께 백업한다. 서비스는 멈추지 않는다.
#   sudo ./deploy/backup.sh                    /var/backups/docai/<날짜-시각>/ 에 저장, 14일 지난 것은 지움
#   sudo ./deploy/backup.sh --dir /mnt/backup  저장 위치 바꾸기(환경 변수 BACKUP_DIR 도 됨)
#   KEEP_DAYS=30 sudo ./deploy/backup.sh       보관 기간 바꾸기
#   BACKUP_RSYNC_TARGET=user@host:/backups/docai  지정하면 끝난 뒤 다른 서버로 rsync 복사
# .env(키·비밀번호)는 백업에 넣지 않는다. 따로 안전한 곳에 보관한다.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

KEEP_DAYS="${KEEP_DAYS:-14}"
NAME=""
while [ $# -gt 0 ]; do
  case "$1" in
    --dir) BACKUP_DIR="${2:?--dir 뒤에 폴더를 적으세요}"; shift ;;
    --name) NAME="${2:?}"; shift ;;   # restore.sh 가 복원 전 백업에 쓴다
    -h|--help) sed -n '2,7p' "$0"; exit 0 ;;
    *) die "알 수 없는 옵션: $1" ;;
  esac
  shift
done

[ -f "$ENV_FILE" ] || die ".env 가 없습니다($ENV_FILE)."
compose ps --status running --services 2>/dev/null | grep -qx db || die "db 컨테이너가 떠 있지 않습니다."
compose ps --status running --services 2>/dev/null | grep -qx worker || die "worker 컨테이너가 떠 있지 않습니다(파일 볼륨을 읽는 데 씁니다)."

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"   # 사용자 문서가 들어 있다

# 동시에 두 번 돌지 않게 잠근다(cron 과 수동 실행이 겹칠 때).
exec 9>"$BACKUP_DIR/.lock"
flock -n 9 || die "다른 백업이 진행 중입니다."

TS="${NAME:-$(date +%Y%m%d-%H%M%S)}"
DEST="$BACKUP_DIR/$TS"
TMP="$DEST.tmp"
[ -e "$DEST" ] && die "이미 있습니다: $DEST"
rm -rf "$TMP"; mkdir -p "$TMP"
trap 'rm -rf "$TMP"' EXIT

step "DB 덤프 (pg_dump, custom 형식)"
compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -Z 6' > "$TMP/db.dump"
[ -s "$TMP/db.dump" ] || die "DB 덤프가 비어 있습니다."
info "$(du -h "$TMP/db.dump" | cut -f1)"

step "업로드 파일 (files 볼륨)"
compose exec -T worker tar -C /data -czf - files > "$TMP/files.tar.gz"
tar -tzf "$TMP/files.tar.gz" > /dev/null || die "파일 묶음이 깨졌습니다."
info "$(du -h "$TMP/files.tar.gz" | cut -f1), 파일 $(tar -tzf "$TMP/files.tar.gz" | grep -vc '/$')개"

step "기록·검증값"
{
  echo "created_at=$(date -Iseconds)"
  echo "git_commit=$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo unknown)"
  echo "migrations=$(db_query "SELECT string_agg(name, ',' ORDER BY name) FROM schema_migrations")"
  echo "users=$(db_query 'SELECT count(*) FROM users')"
  echo "documents=$(db_query 'SELECT count(*) FROM documents')"
  echo "embedding_model=$(env_get EMBEDDING_MODEL)"
} > "$TMP/manifest.txt"
(cd "$TMP" && sha256sum db.dump files.tar.gz > SHA256SUMS)
sed 's/^/    /' "$TMP/manifest.txt"

mv "$TMP" "$DEST"
trap - EXIT
chmod -R go-rwx "$DEST"

# 오래된 백업 정리(복원 전 자동 백업 pre-restore-* 도 같은 기준)
find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d \( -name '20*' -o -name 'pre-restore-*' \) ! -name '*.tmp' \
  -mtime +"$KEEP_DAYS" -print -exec rm -rf {} + | sed 's/^/    지움: /'

if [ -n "${BACKUP_RSYNC_TARGET:-}" ]; then
  step "다른 서버로 복사 ($BACKUP_RSYNC_TARGET)"
  rsync -a "$DEST" "$BACKUP_RSYNC_TARGET/" || die "rsync 실패(백업 자체는 $DEST 에 있음)"
fi

step "완료: $DEST"
