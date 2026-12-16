#!/usr/bin/env bash
# 서비스 상태 점검. 문제가 있으면 종료 코드 1.
#   ./deploy/healthcheck.sh            모든 항목 출력
#   ./deploy/healthcheck.sh --quiet    문제가 있을 때만 출력(cron 용)
#   ./deploy/healthcheck.sh --wait 600 모두 정상이 될 때까지 최대 600초 기다림(배포 직후)
set -uo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

QUIET=0; WAIT=0
while [ $# -gt 0 ]; do
  case "$1" in
    --quiet) QUIET=1 ;;
    --wait) WAIT="${2:?--wait 뒤에 초를 적으세요}"; shift ;;
    -h|--help) sed -n '2,6p' "$0"; exit 0 ;;
    *) die "알 수 없는 옵션: $1" ;;
  esac
  shift
done

[ -f "$ENV_FILE" ] || die ".env 가 없습니다($ENV_FILE)."

FAILS=0; WARNS=0; OUT=()
ok()   { OUT+=("${C_OK}정상${C_END} $*"); }
bad()  { OUT+=("${C_ERR}실패${C_END} $*"); FAILS=$((FAILS + 1)); }
note() { OUT+=("${C_WARN}주의${C_END} $*"); WARNS=$((WARNS + 1)); }

run_checks() {
  FAILS=0; WARNS=0; OUT=()

  # 1) 컨테이너: 떠 있고, 헬스체크가 있으면 healthy
  local services=(db embed converter worker web)
  is_prod && services+=(caddy)
  local ps; ps="$(compose ps --all --format '{{.Service}} {{.State}} {{.Health}}' 2>/dev/null)"
  local svc state health
  for svc in "${services[@]}"; do
    read -r _ state health <<<"$(grep -E "^$svc " <<<"$ps" | head -n 1)"
    if [ -z "${state:-}" ]; then bad "컨테이너 $svc: 없음(docker compose up 이 필요)"
    elif [ "$state" != "running" ]; then bad "컨테이너 $svc: $state"
    elif [ -n "${health:-}" ] && [ "$health" != "healthy" ]; then
      if [ "$health" = "starting" ]; then bad "컨테이너 $svc: 시작 중"; else bad "컨테이너 $svc: $health"; fi
    else ok "컨테이너 $svc"; fi
    state=""; health=""
  done

  # 2) 앱(web → DB). 컨테이너 안에서 직접 부르므로 도메인·인증서와 무관하다.
  local health_json
  health_json="$(compose exec -T web node -e '
    fetch("http://127.0.0.1:3000/api/health").then(r => r.text()).then(t => { console.log(t) }).catch(() => process.exit(1))
  ' 2>/dev/null)"
  if grep -q '"ok":true' <<<"$health_json"; then ok "앱 /api/health ($health_json)"
  else bad "앱 /api/health 응답 이상: ${health_json:-응답 없음}"; fi

  # 3) 외부 주소(HTTPS)와 인증서 만료일
  if is_prod; then
    local domain url code
    domain="$(env_get DOMAIN)"; url="https://$domain/api/health"
    local curl_opts=(-s -o /dev/null -w '%{http_code}' --max-time 15)
    [ "$domain" = "localhost" ] && curl_opts+=(-k)   # 로컬 시험용 자체 서명 인증서
    code="$(curl "${curl_opts[@]}" "$url" 2>/dev/null || true)"
    if [ "$code" = "200" ]; then ok "외부 접속 $url"
    else bad "외부 접속 $url → HTTP ${code:-연결 실패} (DNS A 레코드, 80·443 포트, caddy 로그 확인)"; fi

    if [ "$domain" != "localhost" ]; then
      local end days
      end="$(echo | timeout 15 openssl s_client -connect "$domain:443" -servername "$domain" 2>/dev/null \
             | openssl x509 -noout -enddate 2>/dev/null | cut -d= -f2)"
      if [ -n "$end" ]; then
        days=$(( ( $(date -d "$end" +%s) - $(date +%s) ) / 86400 ))
        if [ "$days" -lt 7 ]; then bad "인증서 만료까지 ${days}일(caddy 로그 확인)"
        elif [ "$days" -lt 20 ]; then note "인증서 만료까지 ${days}일(Caddy가 보통 30일 전에 갱신)"
        else ok "인증서 만료까지 ${days}일"; fi
      fi
    fi
  fi

  # 4) 문서 처리 대기열: 30분 넘게 멈춘 작업
  local q
  q="$(db_query "SELECT count(*) FILTER (WHERE status='queued' AND created_at < now() - interval '30 minutes'),
                        count(*) FILTER (WHERE status='processing' AND started_at < now() - interval '30 minutes'),
                        count(*) FILTER (WHERE status='failed' AND finished_at > now() - interval '1 day')
                 FROM documents" 2>/dev/null)"
  if [ -z "$q" ]; then bad "DB 조회 실패(db 컨테이너 확인)"
  else
    local queued processing failed
    IFS='|' read -r queued processing failed <<<"$q"
    if [ "$queued" -gt 0 ] || [ "$processing" -gt 0 ]; then
      bad "문서 처리 멈춤: 대기 ${queued}건·처리 중 ${processing}건이 30분 넘음(worker 로그 확인)"
    else ok "문서 처리 대기열"; fi
    [ "$failed" -gt 0 ] && note "최근 하루 처리 실패 문서 ${failed}건(파일 문제일 수 있음)"
  fi

  # 5) 디스크
  local root used
  root="$(docker info -f '{{.DockerRootDir}}' 2>/dev/null || echo /)"
  used="$(df -P "$root" | awk 'NR==2 { gsub("%", "", $5); print $5 }')"
  if [ "$used" -ge 95 ]; then bad "디스크 사용 ${used}% ($root)"
  elif [ "$used" -ge 85 ]; then note "디스크 사용 ${used}% ($root)"
  else ok "디스크 사용 ${used}%"; fi

  # 6) 백업이 최근에 있었는지(백업 폴더가 있을 때만)
  if [ -d "$BACKUP_DIR" ]; then
    local latest age
    latest="$(find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name '20*' ! -name '*.tmp' -printf '%T@\n' 2>/dev/null | sort -n | tail -n 1)"
    if [ -z "$latest" ]; then note "백업이 아직 없음($BACKUP_DIR)"
    else
      age=$(( ( $(date +%s) - ${latest%.*} ) / 3600 ))
      if [ "$age" -gt 48 ]; then note "마지막 백업이 ${age}시간 전"; else ok "마지막 백업 ${age}시간 전"; fi
    fi
  fi
}

deadline=$(( $(date +%s) + WAIT ))
while :; do
  run_checks
  [ "$FAILS" -eq 0 ] && break
  [ "$(date +%s)" -ge "$deadline" ] && break
  [ "$QUIET" -eq 0 ] && printf '%s기다리는 중… 실패 %d건%s\n' "$C_DIM" "$FAILS" "$C_END"
  sleep 10
done

if [ "$QUIET" -eq 0 ] || [ "$FAILS" -gt 0 ]; then
  [ "$QUIET" -eq 1 ] && echo "[$(date '+%F %T')] docai 점검"
  printf '%s\n' "${OUT[@]}"
  if [ "$FAILS" -gt 0 ]; then echo "결과: 실패 ${FAILS}건, 주의 ${WARNS}건"; else echo "결과: 정상 (주의 ${WARNS}건)"; fi
fi
[ "$FAILS" -eq 0 ]
