"""문장 뜻 비교용 내장 모델(multilingual-e5-small, ONNX 8비트, 약 118MB). 인터넷·AI 토큰 없이 이 PC에서만 돈다.
결과 벡터는 길이 1로 맞춘 384차원이라, 두 벡터의 내적이 곧 뜻이 비슷한 정도다.
e5 모델은 질문에 "query: ", 문서에 "passage: "를 붙여야 하고, 유사도가 0.75~0.9의 좁은 범위에 몰린다
(search.py 의 rescale 이 이를 0~1로 편다)."""
from __future__ import annotations

import threading
from pathlib import Path

import numpy as np

DIM = 384


class Embedder:
    def __init__(self, model_dir: Path, max_tokens: int = 256):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.tok = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self.tok.enable_truncation(max_length=max_tokens)
        self.tok.enable_padding()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2  # 색인 중에도 PC가 느려지지 않게
        self.sess = ort.InferenceSession(str(model_dir / "model_quantized.onnx"), opts, providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.sess.get_inputs()}
        self.lock = threading.Lock()

    def encode(self, texts: list[str], kind: str = "passage", batch: int = 16) -> np.ndarray:
        prefix = "query: " if kind == "query" else "passage: "
        texts = [prefix + t for t in texts]
        out = []
        for i in range(0, len(texts), batch):
            enc = self.tok.encode_batch(texts[i:i + batch])
            ids = np.array([e.ids for e in enc], dtype=np.int64)
            mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
            feed = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in self.inputs:
                feed["token_type_ids"] = np.zeros_like(ids)
            with self.lock:
                hidden = self.sess.run(None, feed)[0]
            v = (hidden * mask[..., None]).sum(1) / np.maximum(mask.sum(1, keepdims=True), 1)
            out.append(v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9))
        return np.vstack(out).astype(np.float32) if out else np.zeros((0, DIM), np.float32)
