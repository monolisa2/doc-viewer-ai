# 모아 허브 (나만 쓰는 서버)

Cloudflare Workers 위에서 도는 작은 서버입니다. 내 기기(전화기, 여러 PC)가 한 번 로그인해서 씁니다.

- **AI 키 보관**: DeepSeek 키는 허브에만 암호로 잠가 둡니다(D1, AES-GCM). 기기에는 기기 열쇠(token)만 남습니다.
- **키 없이도 AI**: DeepSeek 키가 없으면 요약·회의록·할 일·묻기·PC 의 AI 를 Cloudflare 무료 AI(`mistral-small-3.1-24b-instruct`, 하루 한도 안)로 합니다. 키를 넣으면 DeepSeek 를 씁니다.
- **AI 대신 보내기**: `POST /v1/chat/completions` (OpenAI 꼴 그대로 DeepSeek 로). PC 모아의 ‘AI에게 묻기’가 씁니다.
- **메모 맞추기**: `GET /api/notes?since=`, `PUT /api/notes/:uid` (나중에 고친 쪽이 이김, 지우기도 전달).
- **녹음**: `PUT/GET /api/notes/:uid/audio` (1.4MB 조각으로 D1에 저장, 60일 뒤 지움. 글은 남김).
- **받아쓰기**: `POST /api/notes/:uid/stt` (16kHz WAV 25초 조각, Workers AI `whisper-large-v3-turbo`, 하루 무료 한도 안).
- **요약·회의록·할 일·화자 구분**: `POST /api/notes/:uid/summary|minutes|todo|talk`. 녹음에 `auto: "minutes"` 이 붙어 있으면 전화기가 꺼져도 10분마다 허브가 마저 만듭니다.
- **내 기록에 묻기**: `POST /api/ask {q}` — 질문과 겹치는 낱말이 많은 메모(최대 6개)를 근거로 DeepSeek 가 답하고 근거 메모를 돌려줍니다.
- **사진 글자 읽기**: `POST /api/ocr {image: data URL}` — Workers AI `llama-4-scout-17b-16e-instruct`(한국어 잘 읽음, 하루 무료 한도 안).
- **전화기용 모아**: 허브 주소(`/`)에서 `site/m` 을 그대로 엽니다(`build.mjs` 가 넣음).

## 처음 설정
1. 허브 주소를 열고(전화기) 또는 PC 모아 → 설정 → 모아 허브에 주소를 넣습니다.
2. 처음 한 번은 **설정 코드**, 새 비밀번호(8자 이상), DeepSeek 키를 넣습니다. 그 뒤로는 비밀번호만 넣으면 됩니다.
3. 비밀번호를 10번 틀리면 15분 잠깁니다. 잃어버린 기기는 연결을 끊으면 그 열쇠가 바로 막힙니다.

## 배포 (관리자)
```bash
cd hub && npm install
export CLOUDFLARE_API_TOKEN=... CLOUDFLARE_ACCOUNT_ID=...
npx wrangler d1 create moa-hub            # 처음 한 번, 나온 database_id 를 wrangler.toml 에
npx wrangler d1 execute DB --remote --file schema.sql
npx wrangler deploy
openssl rand -hex 32 | npx wrangler secret put ENC_KEY       # 바꾸면 저장된 키·비밀번호를 못 씀
echo "<설정 코드>" | npx wrangler secret put SETUP_CODE
```
토큰 권한: Workers 스크립트·D1·Workers AI 편집, 계정 설정 읽기. R2·KV 는 쓰지 않습니다.
