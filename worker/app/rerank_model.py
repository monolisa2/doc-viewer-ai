"""검색 재정렬(리랭킹) 모델 로더. embed 서비스가 쓰고, 이미지 빌드 때 미리 내려받는 데도 쓴다.
기본 모델: BAAI/bge-reranker-v2-m3(다국어, Apache-2.0)의 int8 ONNX 변환본(onnx-community, 약 570MB).
fastembed 기본 목록에 없는 모델이라 사용자 정의 모델로 등록해 쓴다.
RERANK_MODEL=off 이거나 RERANK_PROVIDER=off(저사양 프로필 기본값)이면 모델을 메모리에 올리지 않는다."""
import os

DEFAULT = "onnx-community/bge-reranker-v2-m3-ONNX"
CUSTOM = {
    DEFAULT: {"model_file": "onnx/model_int8.onnx", "description": "bge-reranker-v2-m3 int8 (multilingual)",
              "license": "apache-2.0", "size_in_gb": 0.57},
}


def model_name() -> str | None:
    if (os.environ.get("RERANK_PROVIDER") or "").strip().lower() == "off":
        return None
    name = (os.environ.get("RERANK_MODEL") or DEFAULT).strip()
    return None if name.lower() in ("off", "none", "0") else name


def load(name: str, cache_dir: str, threads: int):
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    if name in CUSTOM and name not in {m["model"] for m in TextCrossEncoder.list_supported_models()}:
        from fastembed.common.model_description import ModelSource

        spec = CUSTOM[name]
        TextCrossEncoder.add_custom_model(model=name, sources=ModelSource(hf=name), model_file=spec["model_file"],
                                          description=spec["description"], license=spec["license"],
                                          size_in_gb=spec["size_in_gb"])
    return TextCrossEncoder(name, cache_dir=cache_dir, threads=threads)


if __name__ == "__main__":  # 이미지 빌드 때: python -m app.rerank_model
    n = model_name()
    if n:
        load(n, os.environ.get("FASTEMBED_CACHE_PATH", "/models"), 1)
        print(f"rerank model ready: {n}")
