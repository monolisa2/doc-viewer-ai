# 모아 안드로이드 앱

모아 허브의 전화기 화면(`site/m`)을 여는 작은 앱입니다. 웹이 못 하는 일만 앱이 맡습니다.

- **화면이 꺼져도 녹음**: 앱이 직접 녹음하고(AAC m4a), 녹음하는 동안 알림을 띄워 꺼지지 않게 붙잡습니다.
- **바로 녹음**: 앱 아이콘을 길게 누르면 ‘바로 녹음’.
- **공유 → 모아**: 다른 녹음 앱의 파일을 받아 받아쓰기.
- **보내기·저장·인쇄(PDF)**, **사진 찍어 글자 읽기**.

받기: <https://github.com/monolisa2/doc-viewer-ai/releases/download/android/Moa.apk>
(설치할 때 ‘출처를 알 수 없는 앱 허용’이 필요합니다.)

## 빌드

```bash
cd android && gradle assembleRelease      # Gradle 8.14, JDK 17+, Android SDK 35
```

- 여는 허브 주소는 `gradle.properties` 의 `moaHub` 입니다(`-PmoaHub=https://...` 로 바꿈).
- 서명 열쇠는 저장소에 두지 않습니다. CI 는 비밀 값 `MOA_KEYSTORE_B64`, `MOA_KEY_PASS` 가 있을 때만 서명해 릴리스 `android` 에 올립니다(없으면 빌드만).
  같은 열쇠로 서명해야 업데이트가 덮어 설치됩니다.
