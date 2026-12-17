"""AI 모델 연결. 공급자가 달라도 chat(...) 하나로 부른다: Claude(Anthropic), DeepSeek(OpenAI 호환), 내 PC의 Ollama.

대화는 OpenAI 꼴의 공통 형식으로 들고 다닌다:
  {"role": "user", "content": str}
  {"role": "assistant", "content": str, "tool_calls": [{"id", "name", "args"}], "_raw": 공급자가 준 원래 블록(있으면)}
  {"role": "tool", "tool_call_id": str, "name": str, "content": str}
도구는 {"name", "description", "parameters"(JSON Schema)} 목록이다.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

PROVIDERS = {
    "claude": {"label": "Claude (Anthropic)", "model": "claude-opus-5-5", "key": True, "external": "Anthropic"},
    "deepseek": {"label": "DeepSeek", "model": "deepseek-chat", "base": "https://api.deepseek.com", "key": True, "external": "DeepSeek(중국 소재 회사)"},
    "ollama": {"label": "내 PC의 모델 (Ollama)", "model": "", "base": "http://127.0.0.1:11434/v1", "key": False, "external": ""},
    # 모아 허브: 내 서버가 가진 키로 DeepSeek 를 쓴다. 주소와 열쇠는 허브 연결에서 채운다.
    "hub": {"label": "모아 허브 (내 서버)", "model": "hub", "base": "", "key": True, "external": "모아 허브(→ DeepSeek)"},
}


class LLMError(Exception):
    pass


def chat(cfg: dict, key: str, system: str, messages: list[dict], tools: list[dict], timeout: float = 120) -> dict:
    """한 번 묻는다. {"text": 답, "calls": [{"id","name","args"}], "assistant": 대화에 이어 붙일 메시지}"""
    p = cfg.get("provider")
    if p not in PROVIDERS:
        raise LLMError("AI가 연결되어 있지 않습니다. 설정에서 연결해 주세요.")
    model = (cfg.get("model") or PROVIDERS[p]["model"]).strip()
    if not model:
        raise LLMError("모델 이름을 설정에 적어 주세요. 예: qwen2.5:7b")
    if PROVIDERS[p]["key"] and not key:
        raise LLMError("모아 허브에 연결되어 있지 않습니다. 설정에서 연결해 주세요." if p == "hub" else "API 키가 없습니다. 설정에서 넣어 주세요.")
    if p == "claude":
        return _anthropic(model, key, system, messages, tools, timeout)
    base = (cfg.get("base") or PROVIDERS[p]["base"]).rstrip("/")
    if not base.startswith(("http://", "https://")):
        raise LLMError("주소는 http:// 또는 https:// 로 시작해야 합니다.")
    return _openai(base, model, key, system, messages, tools, timeout, local=p == "ollama")


# ───────── OpenAI 호환(DeepSeek, Ollama)
def _openai(base, model, key, system, messages, tools, timeout, local=False) -> dict:
    msgs = [{"role": "system", "content": system}]
    for m in messages:
        if m["role"] == "assistant":
            o = {"role": "assistant", "content": m.get("content") or ""}
            if m.get("tool_calls"):
                o["tool_calls"] = [{"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": json.dumps(c["args"], ensure_ascii=False)}} for c in m["tool_calls"]]
            msgs.append(o)
        elif m["role"] == "tool":
            msgs.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
        else:
            msgs.append({"role": "user", "content": m["content"]})
    body = {"model": model, "messages": msgs, "max_tokens": 4096, "stream": False}
    if tools:
        body["tools"] = [{"type": "function", "function": t} for t in tools]
    headers = {"Content-Type": "application/json", "User-Agent": "Moa-PC/1"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(base + "/chat/completions", json.dumps(body).encode("utf-8"), headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read(20 * 1024 * 1024))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise LLMError("API 키가 맞지 않습니다. 설정에서 다시 넣어 주세요.") from None
        if e.code == 402:
            raise LLMError("AI 서비스의 잔액이 부족합니다.") from None
        if e.code == 404:
            raise LLMError(f"모델을 찾지 못했습니다: {model}") from None
        if e.code == 429:
            raise LLMError("요청이 너무 많습니다. 잠시 뒤에 다시 해 주세요.") from None
        raise LLMError(f"AI 서비스가 오류를 돌려줬습니다({e.code}).") from None
    except (urllib.error.URLError, OSError, ValueError):
        raise LLMError("내 PC의 Ollama에 연결하지 못했습니다. Ollama가 켜져 있는지 확인해 주세요." if local else "AI 서비스에 연결하지 못했습니다. 인터넷 연결을 확인해 주세요.") from None
    try:
        msg = data["choices"][0]["message"]
    except (KeyError, IndexError, TypeError):
        raise LLMError("AI 서비스의 답을 읽지 못했습니다.") from None
    calls = []
    for c in msg.get("tool_calls") or []:
        fn = c.get("function") or {}
        try:
            args = json.loads(fn.get("arguments") or "{}")
        except ValueError:
            args = {}
        calls.append({"id": str(c.get("id") or f"call{len(calls)}"), "name": str(fn.get("name") or ""), "args": args if isinstance(args, dict) else {}})
    text = msg.get("content") or ""
    return {"text": text, "calls": calls, "assistant": {"role": "assistant", "content": text, "tool_calls": calls}}


# ───────── Claude
def _anthropic(model, key, system, messages, tools, timeout) -> dict:
    try:
        import anthropic
    except ImportError:
        raise LLMError("Claude 연결 부분이 설치되어 있지 않습니다.") from None
    msgs: list[dict] = []
    for m in messages:
        if m["role"] == "assistant":
            content = m.get("_raw")
            if content is None:
                content = ([{"type": "text", "text": m["content"]}] if m.get("content") else []) + [
                    {"type": "tool_use", "id": c["id"], "name": c["name"], "input": c["args"]} for c in m.get("tool_calls") or []]
            msgs.append({"role": "assistant", "content": content})
        elif m["role"] == "tool":
            block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]}
            if msgs and msgs[-1]["role"] == "user" and isinstance(msgs[-1]["content"], list):
                msgs[-1]["content"].append(block)        # 한 번에 부른 도구들의 결과는 한 메시지에 모은다
            else:
                msgs.append({"role": "user", "content": [block]})
        else:
            msgs.append({"role": "user", "content": m["content"]})
    kw = {"model": model, "max_tokens": 4096, "system": system, "messages": msgs}
    if tools:
        kw["tools"] = [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]} for t in tools]
    try:
        r = anthropic.Anthropic(api_key=key, timeout=timeout, max_retries=1).messages.create(**kw)
    except anthropic.AuthenticationError:
        raise LLMError("API 키가 맞지 않습니다. 설정에서 다시 넣어 주세요.") from None
    except anthropic.NotFoundError:
        raise LLMError(f"모델을 찾지 못했습니다: {model}") from None
    except anthropic.RateLimitError:
        raise LLMError("요청이 너무 많습니다. 잠시 뒤에 다시 해 주세요.") from None
    except anthropic.APIConnectionError:
        raise LLMError("AI 서비스에 연결하지 못했습니다. 인터넷 연결을 확인해 주세요.") from None
    except anthropic.APIStatusError as e:
        raise LLMError(f"AI 서비스가 오류를 돌려줬습니다({e.status_code}).") from None
    if r.stop_reason == "refusal":
        raise LLMError("AI가 이 요청에는 답하지 않았습니다.")
    text = "".join(b.text for b in r.content if b.type == "text")
    calls = [{"id": b.id, "name": b.name, "args": dict(b.input or {})} for b in r.content if b.type == "tool_use"]
    return {"text": text, "calls": calls, "assistant": {"role": "assistant", "content": text, "tool_calls": calls, "_raw": r.content}}
