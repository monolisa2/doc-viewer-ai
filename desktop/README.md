# 모아찾기 — 문서 찾기·화면 캡처·PDF·압축·메모를 한데 모은 Windows 프로그램

고른 폴더의 문서를 미리 읽어 두고(색인), 질문하면 **문서 안의 내용**에서 찾아 관련 문장을 정리해 보여 줍니다.
설치한 뒤에는 **인터넷도, AI 토큰(외부 AI 사용료)도 쓰지 않습니다.** 문서는 PC 밖으로 나가지 않습니다.

- 읽는 형식: 한글(HWP·HWPX), PDF, 워드(DOCX), 엑셀(XLSX), 파워포인트(PPTX), 텍스트(TXT·MD·CSV)
- 찾는 방식: ① 낱말 일치(띄어쓰기가 달라도 찾음) + ② 뜻이 비슷한 문장(내장 모델). "월급날"로 물어도 "급여 지급일"을 찾습니다.
- 결과: 질문과 가장 가까운 문장을 뽑은 **정리**, 파일별 관련 부분과 쪽·시트 위치, 미리보기, 파일 열기·폴더에서 보기
- 바뀐 파일은 10분마다 자동으로 다시 읽고, 지운 파일은 색인에서도 뺍니다.

## 함께 들어 있는 도구

| 도구 | 하는 일 |
|---|---|
| 이름으로 찾기 | 고른 폴더의 모든 파일(사진·압축 파일 포함)을 이름 일부로 바로 찾기 |
| 화면 캡처 | 영역·전체 화면 찍기, 3·5초 뒤 찍기, 꾸미기(네모·화살표·펜·형광펜·글자·모자이크·자르기), 클립보드 복사, 움직이는 그림(GIF, 최대 30초) 녹화. 단축키 Ctrl+Alt+A(영역)·S(전체)·R(녹화 멈춤) |
| PDF 도구 | 합치기, 쪽 뽑기, 나누기, 돌리기, 그림으로 저장, 그림→PDF, 글자 뽑기 |
| 압축 | 파일·폴더를 ZIP으로 묶기, ZIP 풀기(암호, 깨진 한글 이름 바로잡기) |
| 메모 | 적는 대로 저장, 고정, 찾기(문서 찾기 결과에도 함께 나옴) |

결과물은 `문서\모아찾기` 폴더(캡처·PDF·압축)에 저장됩니다. 모든 처리는 이 PC 안에서만 합니다.

## 설치 파일 받기

GitHub 저장소 → **Actions** → **desktop** → 가장 최근의 초록색 실행 → 아래 **Artifacts** 의 `MoaFinder-Setup` 을 받습니다.
압축을 풀어 `MoaFinder-Setup-*.exe` 를 실행하면 됩니다(관리자 권한 불필요, Windows 10·11).
아직 코드 서명을 하지 않아 처음 실행할 때 "Windows의 PC 보호" 창이 뜰 수 있습니다 → **추가 정보 → 실행**.

## 한계 (솔직하게)

- 답을 새 문장으로 **지어서 써 주지는 않습니다.** 문서에 있는 문장을 그대로 뽑아 보여 줍니다(그래서 토큰이 들지 않고, 없는 말을 지어내지 않습니다).
- 스캔한 PDF·사진 속 글자(OCR), 암호 걸린 문서, 배포용 한글 문서, 예전 HWP(97 이하), 예전 오피스(DOC·XLS·PPT)는 아직 못 읽습니다.
- 한글·워드는 쪽 번호를 알 수 없어 위치가 표시되지 않습니다(PDF는 쪽, 엑셀은 시트, 파워포인트는 슬라이드 표시).
- 녹화는 소리 없는 GIF입니다(동영상 MP4 아님). 영역 캡처 창은 주 모니터에만 뜹니다.
- 압축은 ZIP만 다룹니다(7z·RAR·ALZ·EGG 아님). AES 방식 암호 ZIP은 풀지 못합니다.
- 인터넷 동영상 내려받기 기능은 넣지 않았습니다(서비스 약관·저작권 문제).
- 문서 1만 개 정도까지를 염두에 둔 구조입니다(조각 벡터를 메모리에 올려 비교).

## 개발자용

```bash
cd desktop
pip install -r requirements-dev.txt
# 내장 모델(약 118MB, MIT): Xenova/multilingual-e5-small 의 onnx/model_quantized.onnx, tokenizer.json 을 desktop/model/ 에 둔다
python -m docfinder.app --browser      # 브라우저로 실행
MOAFINDER_MODEL=model pytest -q tests  # 테스트(모델이 없으면 뜻 검색 테스트만 건너뜀)
pyinstaller --noconfirm build/moafinder.spec   # Windows에서: dist/MoaFinder/MoaFinder.exe
```

구조: `docfinder/extract.py`(형식별 읽기) → `indexer.py`(조각·벡터) → `store.py`(SQLite + FTS5) → `search.py`(찾기·정리)
→ `server.py`(127.0.0.1 전용 서버, 실행마다 새 토큰) → `ui/`(화면) → `app.py`(창: pywebview/WebView2).
색인은 `%LOCALAPPDATA%\MoaFinder\index.db` 에만 저장합니다. 프로그램을 지운 뒤 이 폴더를 지우면 흔적이 남지 않습니다.
글꼴은 프리젠테이션체(SIL OFL), 모델은 multilingual-e5-small(MIT)입니다.
