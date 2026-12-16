#!/usr/bin/env bash
# Google 로그인(OAuth) 설정 도우미. 도메인만 넣으면 Google Cloud 에 붙여 넣을 값을 모두 보여 주고,
# 받은 클라이언트 ID·보안 비밀을 .env 에 넣고(화면에 표시하지 않음), 서버가 실제로 보내는 리디렉션 URI 를 확인한다.
#
#   bash deploy/google-oauth.sh show  docs.example.com   # 1) Google Cloud 에 넣을 값 보기
#   bash deploy/google-oauth.sh save                     # 2) 클라이언트 ID·보안 비밀을 .env 에 저장(입력 숨김)
#   bash deploy/google-oauth.sh check docs.example.com   # 3) 서버가 Google 에 보내는 redirect_uri 확인
# 자세한 단계: docs/google-login.md
set -euo pipefail
cd "$(dirname "$0")/.."

usage() { sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; exit 1; }
cmd="${1:-}"; domain="${2:-}"

norm_domain() {
  local d="${1#http://}"; d="${d#https://}"; d="${d%%/*}"
  [[ "$d" =~ ^[A-Za-z0-9.-]+(:[0-9]+)?$ ]] || { echo "도메인 형식이 아닙니다: $1" >&2; exit 1; }
  echo "$d"
}

# 승인된 도메인(최상위 비공개 도메인)은 보통 마지막 두 칸. co.kr 처럼 두 칸짜리 국가 도메인이면 세 칸.
root_domain() {
  local h="${1%%:*}" IFS=.; read -ra p <<<"$h"; local n=${#p[@]}
  if (( n >= 3 )) && [[ "${p[n-2]}" =~ ^(co|or|go|ac|ne|re|pe|com|net|org)$ ]] && (( ${#p[n-1]} == 2 )); then
    echo "${p[n-3]}.${p[n-2]}.${p[n-1]}"
  else
    echo "${p[n-2]}.${p[n-1]}"
  fi
}

case "$cmd" in
  show)
    [[ -n "$domain" ]] || usage
    d=$(norm_domain "$domain"); base="https://$d"
    cat <<OUT
── Google Cloud 콘솔(https://console.cloud.google.com/auth/overview)에 넣을 값 ──

[브랜딩]
  앱 홈페이지            $base
  개인정보처리방침 링크  $base/privacy
  서비스 약관 링크       $base/terms
  승인된 도메인          $(root_domain "$d")

[데이터 액세스] 범위(scope) 추가 없음 — 기본 openid, email, profile 만 씁니다.

[클라이언트] 웹 애플리케이션
  승인된 자바스크립트 원본   $base
                             http://localhost:3000        (내 PC 개발용, 필요할 때만)
  승인된 리디렉션 URI        $base/api/auth/callback/google
                             http://localhost:3000/api/auth/callback/google   (내 PC 개발용)

[.env]
  DOMAIN=$d
  AUTH_GOOGLE_ID=…   AUTH_GOOGLE_SECRET=…   → 'bash deploy/google-oauth.sh save' 로 넣으세요(화면에 안 보임)
OUT
    ;;
  save)
    [[ -f .env ]] || { echo ".env 가 없습니다. 먼저: cp .env.example .env" >&2; exit 1; }
    read -r -p "클라이언트 ID(…apps.googleusercontent.com): " id
    [[ "$id" =~ ^[0-9]+-[A-Za-z0-9_]+\.apps\.googleusercontent\.com$ ]] || { echo "클라이언트 ID 형식이 아닙니다." >&2; exit 1; }
    read -r -s -p "클라이언트 보안 비밀(입력해도 화면에 안 보임): " secret; echo
    [[ -n "$secret" && "$secret" != *$'\n'* ]] || { echo "보안 비밀이 비었습니다." >&2; exit 1; }
    tmp=$(mktemp); trap 'rm -f "$tmp"' EXIT
    grep -v -E '^(AUTH_GOOGLE_ID|AUTH_GOOGLE_SECRET)=' .env > "$tmp" || true
    printf 'AUTH_GOOGLE_ID=%s\nAUTH_GOOGLE_SECRET=%s\n' "$id" "$secret" >> "$tmp"
    cat "$tmp" > .env; chmod 600 .env
    echo ".env 에 AUTH_GOOGLE_ID, AUTH_GOOGLE_SECRET 을 저장했습니다(권한 600). 반영: 서버 다시 띄우기(docs/google-login.md 6단계)."
    ;;
  check)
    [[ -n "$domain" ]] || usage
    d=$(norm_domain "$domain")
    base="https://$d"; [[ "$d" == localhost* || "$d" == 127.0.0.1* ]] && base="http://$d"
    jar=$(mktemp); trap 'rm -f "$jar"' EXIT
    csrf=$(curl -fsS -c "$jar" "$base/api/auth/csrf" | sed -E 's/.*"csrfToken":"([^"]+)".*/\1/')
    loc=$(curl -sS -o /dev/null -w '%{redirect_url}' -b "$jar" -c "$jar" -X POST \
      --data-urlencode "csrfToken=$csrf" --data-urlencode "callbackUrl=$base/docs" "$base/api/auth/signin/google")
    if [[ "$loc" != https://accounts.google.com/* ]]; then
      echo "Google 로 보내지 않았습니다: ${loc:-응답 없음}"
      echo "→ AUTH_GOOGLE_ID/AUTH_GOOGLE_SECRET 이 .env 에 있고 서버를 다시 띄웠는지 확인하세요."; exit 1
    fi
    ru=$(python3 -c 'import sys,urllib.parse as u; q=u.parse_qs(u.urlparse(sys.argv[1]).query); print(q.get("redirect_uri",[""])[0]); print(q.get("client_id",[""])[0])' "$loc")
    echo "서버가 보내는 redirect_uri : $(sed -n 1p <<<"$ru")"
    echo "클라이언트 ID              : $(sed -n 2p <<<"$ru")"
    if [[ "$(sed -n 1p <<<"$ru")" == "$base/api/auth/callback/google" ]]; then
      echo "OK: Google Cloud 의 '승인된 리디렉션 URI'에 위 주소가 그대로 있으면 됩니다."
    else
      echo "주의: $base/api/auth/callback/google 과 다릅니다. .env 의 DOMAIN·AUTH_URL 을 확인하세요."; exit 1
    fi
    ;;
  *) usage ;;
esac
