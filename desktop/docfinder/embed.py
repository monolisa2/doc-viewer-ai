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
        opts.enable_cpu_mem_arena = False   # 메모리를 쥐고 있지 않게(속도는 같고 수백 MB 덜 쓴다)
        import os
        # 처음 색인을 빨리 끝내되, 다른 일에 쓸 코어 2개는 남긴다(4코어 2개, 6코어 4개, 8코어 이상 6개)
        opts.intra_op_num_threads = max(2, min(6, (os.cpu_count() or 4) - 2))
        self.sess = ort.InferenceSession(str(model_dir / "model_quantized.onnx"), opts, providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.sess.get_inputs()}
        self.lock = threading.Lock()

    def encode(self, texts: list[str], kind: str = "passage", batch: int = 8) -> np.ndarray:
        prefix = "query: " if kind == "query" else "passage: "
        if not texts:
            return np.zeros((0, DIM), np.float32)
        # 같은 글(표의 머리글처럼 되풀이되는 조각)은 한 번만 계산한다
        uniq = list(dict.fromkeys(texts))
        if len(uniq) < len(texts):
            at = {t: i for i, t in enumerate(uniq)}
            return self.encode(uniq, kind, batch)[[at[t] for t in texts]]
        texts = [prefix + t for t in texts]
        # 길이가 비슷한 글끼리 묶어 계산한다(짧은 글이 긴 글 길이만큼 빈칸을 채우느라 느려지지 않게).
        encs = self.tok.encode_batch(texts)
        order = sorted(range(len(encs)), key=lambda i: sum(encs[i].attention_mask))
        res = np.zeros((len(texts), DIM), np.float32)
        for i in range(0, len(order), batch):
            idx = order[i:i + batch]
            width = max(sum(encs[j].attention_mask) for j in idx)
            ids = np.array([encs[j].ids[:width] for j in idx], dtype=np.int64)
            mask = np.array([encs[j].attention_mask[:width] for j in idx], dtype=np.int64)
            feed = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in self.inputs:
                feed["token_type_ids"] = np.zeros_like(ids)
            with self.lock:
                hidden = self.sess.run(None, feed)[0]
            v = (hidden * mask[..., None]).sum(1) / np.maximum(mask.sum(1, keepdims=True), 1)
            res[idx] = v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)
        return res
