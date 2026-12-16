"""Google Gemini API(generativelanguage.googleapis.com) 호출. 표준 라이브러리(urllib)만 쓴다.
키는 GEMINI_API_KEY 환경 변수에서 읽어 x-goog-api-key 헤더로만 보낸다(URL·로그에 남기지 않는다).
무료 등급의 분당 한도(429)·일시 과부하(503)는 RetryInfo 의 대기 시간(없으면 지수 백오프)만큼 기다렸다가 다시 보낸다."""
import json
import logging
import os
import random
import re
import time
import urllib.error
import urllib.request

from . import config

log = logging.getLogger("gemini")

BLOCKED = {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION", "IMAGE_SAFETY"}
RETRYABLE = {429, 500, 502, 503, 504}


class GeminiRefusal(RuntimeError):
    pass


def _thinking(effort: str) -> dict:
    # Gemini 2.x 는 thinkingBudget(토큰 수), 3.x 부터는 thinkingLevel 을 쓴다.
    if config.LLM_MODEL.startswith("gemini-2."):
        return {"thinkingBudget": {"minimal": 0, "low": 1024, "medium": 4096, "high": 8192}.get(effort, 1024)}
    return {"thinkingLevel": effort}


def _retry_delay(body: str) -> float | None:
    m = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', body)
    return float(m.group(1)) if m else None


def generate(system: str, prompt: str, *, max_tokens: int, effort: str, schema: dict | None = None) -> str:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY 가 설정되지 않았습니다.")
    gen = {"maxOutputTokens": max_tokens, "thinkingConfig": _thinking(effort)}
    if schema is not None:
        gen["responseMimeType"] = "application/json"
        gen["responseJsonSchema"] = schema
    payload = json.dumps({
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": gen,
    }).encode()
    url = f"{config.GEMINI_BASE_URL}/models/{config.LLM_MODEL}:generateContent"

    for attempt in range(config.LLM_MAX_RETRIES + 1):
        req = urllib.request.Request(url, data=payload, method="POST",
                                     headers={"content-type": "application/json", "x-goog-api-key": key})
        status, detail = 0, ""
        try:
            with urllib.request.urlopen(req, timeout=config.LLM_TIMEOUT_SEC) as res:
                data = json.loads(res.read())
            break
        except urllib.error.HTTPError as e:
            status, detail = e.code, e.read().decode("utf-8", "replace")
        except (urllib.error.URLError, TimeoutError) as e:
            detail = type(e).__name__
        if status == 429 and re.search(r"PerDay", detail, re.I):
            # 하루 한도는 기다려도 몇 시간 안에 풀리지 않으므로 다시 보내지 않는다.
            raise RuntimeError(f"Gemini 무료 등급 하루 요청 한도 초과(모델 {config.LLM_MODEL})")
        if (status and status not in RETRYABLE) or attempt >= config.LLM_MAX_RETRIES:
            raise RuntimeError(f"Gemini 호출 실패: {status or detail} {detail[:300] if status else ''}".strip())
        wait = min(60.0, _retry_delay(detail) or 2.0 * 2 ** attempt) + random.random() / 2
        log.warning("gemini %s, %.0f초 뒤 다시 시도 (%d/%d)", status or detail, wait, attempt + 1, config.LLM_MAX_RETRIES)
        time.sleep(wait)

    if (data.get("promptFeedback") or {}).get("blockReason"):
        raise GeminiRefusal(data["promptFeedback"]["blockReason"])
    cand = (data.get("candidates") or [{}])[0]
    if cand.get("finishReason") in BLOCKED:
        raise GeminiRefusal(cand["finishReason"])
    parts = (cand.get("content") or {}).get("parts") or []
    return "".join(p.get("text", "") for p in parts if not p.get("thought"))
