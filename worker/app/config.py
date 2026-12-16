"""환경 변수는 이 파일에서만 읽는다."""
import os


def _int(name: str, default: int) -> int:
    try:
        v = int(os.environ.get(name, ""))
        return v if v > 0 else default
    except ValueError:
        return default


DATABASE_URL = os.environ.get("DATABASE_URL", "")
FILE_STORAGE_DIR = os.environ.get("FILE_STORAGE_DIR", "/data/files")
JOBS_DIR = os.environ.get("JOBS_DIR", "/data/jobs")

# LLM (요약): LLM_PROVIDER 한 줄로 anthropic | gemini | mock 을 바꾼다.
DEFAULT_MODELS = {"anthropic": "claude-opus-5-5", "gemini": "gemini-3.5-flash-lite", "mock": "mock"}
LLM_PROVIDER = (os.environ.get("LLM_PROVIDER") or "anthropic").lower()
if LLM_PROVIDER not in DEFAULT_MODELS:
    LLM_PROVIDER = "anthropic"


def _llm_model() -> str:
    """LLM_MODEL 이 비었거나 다른 공급자의 모델이면 공급자 기본 모델을 쓴다(web/lib/env.ts 와 같은 규칙)."""
    m = (os.environ.get("LLM_MODEL") or "").strip()
    if not m:
        return DEFAULT_MODELS[LLM_PROVIDER]
    if LLM_PROVIDER == "gemini" and not m.startswith("gemini"):
        return DEFAULT_MODELS["gemini"]
    if LLM_PROVIDER == "anthropic" and m.startswith("gemini"):
        return DEFAULT_MODELS["anthropic"]
    return m


LLM_MODEL = _llm_model()
LLM_MAX_RETRIES = _int("LLM_MAX_RETRIES", 5)  # gemini: 429·503 에 다시 보낼 횟수
LLM_TIMEOUT_SEC = _int("LLM_TIMEOUT_SEC", 120)
GEMINI_BASE_URL = (os.environ.get("GEMINI_BASE_URL") or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
LLM_SUMMARY_EFFORT = os.environ.get("LLM_SUMMARY_EFFORT", "low")
LLM_FALLBACKS = os.environ.get("LLM_FALLBACKS", "default")  # default | off

# 임베딩
EMBEDDING_PROVIDER = os.environ.get("EMBEDDING_PROVIDER", "local")  # local | openai_compatible
EMBEDDING_URL = os.environ.get("EMBEDDING_URL", "http://embed:8001")
EMBEDDING_MODEL = os.environ.get("EMBEDDING_MODEL", "")
EMBEDDING_API_KEY = os.environ.get("EMBEDDING_API_KEY", "")
EMBEDDING_DIM = _int("EMBEDDING_DIM", 384)
EMBEDDING_BATCH = _int("EMBEDDING_BATCH", 32)

# 처리 규칙 (SPEC)
CHUNK_SIZE = _int("CHUNK_SIZE", 800)
CHUNK_OVERLAP = _int("CHUNK_OVERLAP", 100)
SCAN_MIN_CHARS_PER_PAGE = _int("SCAN_MIN_CHARS_PER_PAGE", 50)

# 스캔 쪽 OCR(tesseract, 로컬·무료). OCR_ENABLED=0 이면 끄고 예전처럼 '검색·요약 미지원'으로 둔다.
OCR_ENABLED = os.environ.get("OCR_ENABLED", "1") not in ("0", "false", "off", "")
OCR_LANG = os.environ.get("OCR_LANG") or "kor+eng"
OCR_DPI = _int("OCR_DPI", 300)
OCR_PSM = _int("OCR_PSM", 6)
OCR_MAX_PAGES = _int("OCR_MAX_PAGES", 50)
OCR_PAGE_TIMEOUT_SEC = _int("OCR_PAGE_TIMEOUT_SEC", 60)
OCR_JOB_TIMEOUT_SEC = _int("OCR_JOB_TIMEOUT_SEC", 900)  # OCR 이 들어가는 PDF 추출 작업 전체 상한
SUMMARY_SINGLE_PASS_CHARS = _int("SUMMARY_SINGLE_PASS_CHARS", 50_000)
CONVERT_TIMEOUT_SEC = _int("CONVERT_TIMEOUT_SEC", 120)
POLL_INTERVAL_SEC = float(os.environ.get("POLL_INTERVAL_SEC", "2"))
STUCK_AFTER_MIN = _int("STUCK_AFTER_MIN", 15)
MAX_ATTEMPTS = _int("MAX_ATTEMPTS", 3)
