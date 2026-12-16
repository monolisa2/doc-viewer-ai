# Google 로그인 설정 (OAuth 클라이언트 만들기)

운영 서버에서 "Google로 시작하기"가 동작하도록 Google Cloud에 OAuth 클라이언트를 만들고, 받은 값을 `.env`에 넣는 절차입니다.
**서버 도메인만 정해져 있으면 됩니다**(예: `docs.example.com`). 비용은 들지 않습니다(결제 계정 등록 불필요).
화면 이름은 2026년 12월 기준 Google Cloud 콘솔의 **Google 인증 플랫폼(Google Auth Platform)** 메뉴입니다. 영어 화면이면 괄호 안 이름을 보세요.

## 0단계. 넣을 값 미리 뽑기

서버(또는 이 저장소가 있는 PC)에서 도메인만 넣고 실행합니다. 아래 단계에서 붙여 넣을 값이 모두 나옵니다.

```bash
bash deploy/google-oauth.sh show docs.example.com
```

예시 출력(도메인이 `docs.example.com`일 때):

| 넣는 곳 | 값 |
|---|---|
| 앱 홈페이지 | `https://docs.example.com` |
| 개인정보처리방침 링크 | `https://docs.example.com/privacy` |
| 서비스 약관 링크 | `https://docs.example.com/terms` |
| 승인된 도메인 | `example.com` (`docs.example.co.kr`이면 `example.co.kr`) |
| 승인된 자바스크립트 원본 | `https://docs.example.com` |
| 승인된 리디렉션 URI | `https://docs.example.com/api/auth/callback/google` |

내 PC에서도 Google 로그인을 시험하려면 원본에 `http://localhost:3000`, 리디렉션 URI에 `http://localhost:3000/api/auth/callback/google`을 **함께** 넣습니다.

## 1단계. 프로젝트 만들기

1. https://console.cloud.google.com 에 서비스 운영용 Google 계정으로 로그인합니다(개인 계정보다 회사 공용 계정 권장).
2. 맨 위 프로젝트 선택 상자 → **새 프로젝트(New project)** → 이름(예: `docai-prod`) → **만들기**.
3. 만든 프로젝트가 위에 선택되어 있는지 확인합니다.

## 2단계. 동의 화면(브랜딩) 만들기

1. 왼쪽 메뉴(☰) → **API 및 서비스 → OAuth 동의 화면**, 또는 바로 https://console.cloud.google.com/auth/overview 로 갑니다.
   **Google 인증 플랫폼** 화면이 열리면 **시작하기(Get started)**를 누릅니다.
2. **앱 정보**: 앱 이름(사용자에게 보이는 이름, 예: `문서AI`), 사용자 지원 이메일 → **다음**.
3. **대상(Audience)**: **외부(External)** → **다음**. (회사 Google Workspace 사용자만 쓸 서비스면 내부(Internal))
4. **연락처 정보**: 알림 받을 이메일 → **다음** → 정책 동의 → **만들기**.
5. 왼쪽 **브랜딩(Branding)**에서 0단계 표의 **앱 홈페이지, 개인정보처리방침 링크, 서비스 약관 링크, 승인된 도메인**을 넣고 **저장**합니다.
   - 로고는 넣지 않는 것을 권합니다. 로고를 넣으면 Google의 브랜드 확인 심사가 끝날 때까지 기다려야 할 수 있습니다.
   - `/privacy`, `/terms`는 이 서비스에 들어 있는 초안 페이지입니다. 공개 전에 법률 검토를 받아 고칩니다.

## 3단계. 범위(데이터 액세스)는 그대로

**데이터 액세스(Data Access)**에서 아무것도 추가하지 않습니다. 이 서비스는 기본 범위 `openid`, `email`, `profile`만 씁니다.
민감한 범위가 없으므로 Google의 앱 검증(심사) 대상이 아닙니다.

## 4단계. 클라이언트 만들기

1. 왼쪽 **클라이언트(Clients)** → **클라이언트 만들기(Create client)**.
2. **애플리케이션 유형**: **웹 애플리케이션(Web application)**, 이름: 예 `docai-web`.
3. **승인된 자바스크립트 원본** → **URI 추가**: 0단계의 `https://도메인`.
4. **승인된 리디렉션 URI** → **URI 추가**: 0단계의 `https://도메인/api/auth/callback/google`.
   글자 하나까지 같아야 합니다(`https`, `www` 유무, 끝의 `/` 없음).
5. **만들기**를 누르면 **클라이언트 ID**와 **클라이언트 보안 비밀**이 나옵니다.
   보안 비밀은 이 창에서만 전체가 보일 수 있으니 **JSON 다운로드**로 받아 두거나 바로 6단계를 진행합니다.
   이 값은 채팅·메일·저장소에 올리지 않습니다.

## 5단계. 공개 상태로 바꾸기

처음에는 **테스트(Testing)** 상태라, 등록한 테스트 사용자(최대 100명)만 로그인할 수 있습니다.

- 먼저 시험만 할 때: **대상(Audience)** → **테스트 사용자** → **사용자 추가**에 내 Google 계정을 넣습니다.
- 누구나 가입하게 하려면: **대상(Audience)** → **앱 게시(Publish app)** → **프로덕션(In production)**.
  기본 범위만 쓰므로 바로 게시됩니다. (테스트 상태로 두면 로그인이 7일마다 풀릴 수 있습니다)

## 6단계. 서버 .env 에 넣고 다시 띄우기

서버의 저장소 폴더에서:

```bash
bash deploy/google-oauth.sh save
```

클라이언트 ID를 붙여 넣고, 보안 비밀을 붙여 넣습니다(화면에 보이지 않음). `.env`에 `AUTH_GOOGLE_ID`, `AUTH_GOOGLE_SECRET`이 들어가고
파일 권한이 600(소유자만 읽기)이 됩니다. `.env`에 `DOMAIN=docs.example.com`도 있는지 확인한 뒤 다시 띄웁니다.

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

운영 설정에서는 `AUTH_URL`이 자동으로 `https://$DOMAIN`이 되고 개발용 로그인은 꺼집니다.

## 7단계. 확인

```bash
bash deploy/google-oauth.sh check docs.example.com
```

`OK`가 나오면 서버가 Google에 보내는 리디렉션 주소가 4단계에 넣은 값과 같습니다. 그다음 브라우저에서 `https://도메인` → **Google로 시작하기** →
계정 선택 → **내 문서** 화면이 나오면 끝입니다.

## 문제가 생겼을 때

| 화면에 나온 것 | 원인과 해결 |
|---|---|
| `오류 400: redirect_uri_mismatch` | 4단계의 리디렉션 URI가 서버가 보내는 값과 다릅니다. `check`가 보여 준 주소를 그대로 넣습니다. 고친 뒤 반영까지 5분쯤 걸릴 수 있습니다 |
| `오류 403: access_denied` / "앱이 테스트 중" | 5단계: 테스트 사용자에 추가하거나 앱을 게시합니다 |
| `invalid_client` | `.env`의 ID·보안 비밀이 틀렸거나 앞뒤에 공백이 들어갔습니다. `save`를 다시 하고 서버를 다시 띄웁니다 |
| Google로 가지 않고 시작 화면으로 돌아옴 | `.env`에 값이 없거나 서버를 다시 띄우지 않았습니다. `check`가 원인을 알려 줍니다 |
| 로그인 후 `localhost`로 이동 | 운영 설정(`-f docker-compose.prod.yml`)으로 띄우지 않았거나 `DOMAIN`이 비었습니다 |

보안 비밀이 새어 나갔다고 생각되면 **클라이언트** 화면에서 보안 비밀을 새로 만들고(이전 것 사용 중지) 6단계를 다시 합니다.
