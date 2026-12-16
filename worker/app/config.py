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

# LLM (요약)
LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "anthropic")  # anthropic | mock
LLM_MODEL = os.environ.get("LLM_MODEL") or "claude-opus-5-5"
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
SUMMARY_SINGLE_PASS_CHARS = _int("SUMMARY_SINGLE_PASS_CHARS", 50_000)
CONVERT_TIMEOUT_SEC = _int("CONVERT_TIMEOUT_SEC", 120)
POLL_INTERVAL_SEC = float(os.environ.get("POLL_INTERVAL_SEC", "2"))
STUCK_AFTER_MIN = _int("STUCK_AFTER_MIN", 15)
MAX_ATTEMPTS = _int("MAX_ATTEMPTS", 3)
