"""로컬 임베딩 서버(키 불필요). fastembed(ONNX)로 다국어 모델을 돌린다.
POST /embed {"texts": [...], "kind": "query"|"passage"} → {"embeddings": [[...]], "dim": N}
POST /rerank {"query": "...", "texts": [...]} → {"scores": [...]}  (검색 재정렬, cross-encoder. RERANK_MODEL=off 면 404)
web 과 worker 가 같은 서버를 써서 질문·문서 임베딩이 항상 같은 모델로 만들어진다.
내부 네트워크(internal)에만 붙고 외부로 나가지 않는다. 모델은 이미지 빌드 때 내려받아 둔다."""
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from fastembed import TextEmbedding

from app import rerank_model

MODEL = os.environ.get("EMBEDDING_MODEL") or "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
CACHE = os.environ.get("FASTEMBED_CACHE_PATH", "/models")
MAX_TEXTS = 256
MAX_CHARS = 8000

model = TextEmbedding(MODEL, cache_dir=CACHE, threads=int(os.environ.get("EMBED_THREADS", "2")))
lock = threading.Lock()
RERANK_MODEL = rerank_model.model_name()
reranker = rerank_model.load(RERANK_MODEL, CACHE, int(os.environ.get("RERANK_THREADS", "2"))) if RERANK_MODEL else None
rerank_lock = threading.Lock()
MAX_RERANK_TEXTS = 50
IS_E5 = "e5" in MODEL.lower()  # e5 계열은 query:/passage: 접두어가 필요하다


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # 요청 본문(문서 내용)을 로그에 남기지 않는다
        pass

    def _send(self, code: int, body: dict):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            return self._send(200, {"ok": True, "model": MODEL, "dim": len(next(iter(model.embed(["ok"])))),
                                    "rerank_model": RERANK_MODEL})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path == "/rerank":
            return self._rerank()
        if self.path != "/embed":
            return self._send(404, {"error": "not found"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(min(n, 4 * 1024 * 1024)))
            texts = [str(t)[:MAX_CHARS] for t in body["texts"]][:MAX_TEXTS]
            kind = body.get("kind", "passage")
        except Exception:
            return self._send(400, {"error": "bad request"})
        if IS_E5:
            texts = [("query: " if kind == "query" else "passage: ") + t for t in texts]
        with lock:
            vecs = [v.tolist() for v in model.embed(texts)]
        self._send(200, {"embeddings": vecs, "dim": len(vecs[0]) if vecs else 0})

    def _rerank(self):
        if reranker is None:
            return self._send(404, {"error": "rerank disabled"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(min(n, 4 * 1024 * 1024)))
            query = str(body["query"])[:2000]
            texts = [str(t)[:MAX_CHARS] for t in body["texts"]][:MAX_RERANK_TEXTS]
        except Exception:
            return self._send(400, {"error": "bad request"})
        with rerank_lock:
            scores = [float(s) for s in reranker.rerank(query, texts)] if texts else []
        self._send(200, {"scores": scores})


if __name__ == "__main__":
    port = int(os.environ.get("EMBED_PORT", "8001"))
    print(f"[embed] model={MODEL} rerank={RERANK_MODEL} port={port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
