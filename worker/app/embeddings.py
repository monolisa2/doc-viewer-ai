"""임베딩 인터페이스. web/lib/embedding.ts 와 같은 규칙을 쓴다.
 - local: Compose 안의 embed 서비스(키 없이 도는 로컬 다국어 모델, app/embed_server.py)
 - openai_compatible: POST {EMBEDDING_URL}/embeddings 형식의 외부 API(EMBEDDING_API_KEY 필요)"""
import json
import time
import urllib.request

from . import config


def _post(url: str, body: dict, headers: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())


def _embed_once(texts: list[str], kind: str) -> list[list[float]]:
    base = config.EMBEDDING_URL.rstrip("/")
    if config.EMBEDDING_PROVIDER == "openai_compatible":
        res = _post(f"{base}/embeddings", {"model": config.EMBEDDING_MODEL, "input": texts},
                    {"Authorization": f"Bearer {config.EMBEDDING_API_KEY}"})
        vecs = [d["embedding"] for d in sorted(res["data"], key=lambda d: d["index"])]
    else:
        vecs = _post(f"{base}/embed", {"texts": texts, "kind": kind}, {})["embeddings"]
    if len(vecs) != len(texts) or any(len(v) != config.EMBEDDING_DIM for v in vecs):
        raise ValueError(f"임베딩 차원이 EMBEDDING_DIM({config.EMBEDDING_DIM})과 다릅니다.")
    return vecs


def embed(texts: list[str], kind: str = "passage") -> list[list[float]]:
    """묶음(배치)으로 보내고, 실패하면 지수 백오프로 3회 재시도한다."""
    out: list[list[float]] = []
    for i in range(0, len(texts), config.EMBEDDING_BATCH):
        batch = texts[i:i + config.EMBEDDING_BATCH]
        for attempt in range(4):
            try:
                out.extend(_embed_once(batch, kind))
                break
            except Exception:
                if attempt == 3:
                    raise
                time.sleep(2 ** attempt)
    return out


def to_pgvector(v: list[float]) -> str:
    return "[" + ",".join(f"{x:.7g}" for x in v) + "]"
