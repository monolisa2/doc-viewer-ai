"""워커 메인 루프. queued 문서를 하나씩 집어(SELECT … FOR UPDATE SKIP LOCKED) 처리한다.
web 과는 DB의 문서 상태와 공유 파일 볼륨으로만 연결된다."""
import logging
import signal
import sys
import time

import psycopg
from psycopg.rows import dict_row

from . import config
from .errors import UserFacingError
from .pipeline import process
from . import conversions
from .storage import get_storage

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("worker")
_stop = False


def _on_signal(*_):
    global _stop
    _stop = True


CLAIM_SQL = """
UPDATE documents SET status = 'processing', started_at = now(), attempts = attempts + 1, error = NULL
WHERE id = (
  SELECT id FROM documents WHERE status = 'queued'
  ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1
)
RETURNING id, user_id, filename, file_type, original_path, attempts
"""

# 워커가 처리 중에 죽어 processing 에 멈춘 문서를 되살린다.
RECOVER_SQL = """
UPDATE documents SET
  status = CASE WHEN attempts >= %(max)s THEN 'failed' ELSE 'queued' END,
  error  = CASE WHEN attempts >= %(max)s THEN '처리 중 여러 번 중단되어 실패로 표시했습니다. 다시 시도해 주세요.' ELSE NULL END
WHERE status = 'processing' AND started_at < now() - make_interval(mins => %(mins)s)
"""


def run_once(conn) -> bool:
    with conn.transaction():
        doc = conn.execute(CLAIM_SQL).fetchone()
    if not doc:
        return False
    log.info("claimed %s (%s, attempt %s)", doc["id"], doc["file_type"], doc["attempts"])
    try:
        summary, keywords = process(conn, doc)
        n = conn.execute(
            "UPDATE documents SET status = 'ready', summary = %s, keywords = %s, error = NULL, finished_at = now() "
            "WHERE id = %s AND user_id = %s AND status = 'processing'",
            (summary, keywords, doc["id"], doc["user_id"]),
        ).rowcount
        if n == 0:
            _cleanup_if_deleted(conn, doc)
    except Exception as e:
        msg = str(e) if isinstance(e, UserFacingError) else "문서를 처리하는 중 오류가 발생했습니다."
        # 오류 메시지에 문서 본문이 섞이지 않도록 예외 종류만 로그에 남긴다.
        log.warning("failed %s: %s", doc["id"], type(e).__name__ if not isinstance(e, UserFacingError) else msg)
        conn.execute(
            "UPDATE documents SET status = 'failed', error = %s, finished_at = now() WHERE id = %s AND user_id = %s",
            (msg, doc["id"], doc["user_id"]),
        )
        conn.execute("DELETE FROM chunks WHERE document_id = %s", (doc["id"],))
        _cleanup_if_deleted(conn, doc)
    return True


def _cleanup_if_deleted(conn, doc):
    """처리 중에 사용자가 문서를 지웠거나 탈퇴했다면 워커가 만든 변환본까지 지운다."""
    import shutil
    row = conn.execute("SELECT 1 FROM documents WHERE id = %s", (doc["id"],)).fetchone()
    if row:
        return
    shutil.rmtree(get_storage().path(f"{doc['user_id']}/{doc['id']}"), ignore_errors=True)
    if not conn.execute("SELECT 1 FROM users WHERE id = %s", (doc["user_id"],)).fetchone():
        shutil.rmtree(get_storage().path(str(doc["user_id"])), ignore_errors=True)


def main():
    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)
    log.info("worker started (llm=%s, embedding=%s)", config.LLM_PROVIDER, config.EMBEDDING_PROVIDER)
    last_recover = 0.0
    while not _stop:
        try:
            with psycopg.connect(config.DATABASE_URL, row_factory=dict_row, autocommit=True) as conn:
                while not _stop:
                    if time.monotonic() - last_recover > 60:
                        conn.execute(RECOVER_SQL, {"max": config.MAX_ATTEMPTS, "mins": config.STUCK_AFTER_MIN})
                        conversions.housekeeping(conn)
                        last_recover = time.monotonic()
                    # 변환은 금방 끝나므로 문서 처리보다 먼저 집는다(사용자가 화면에서 기다리고 있음).
                    if not conversions.run_once(conn) and not run_once(conn):
                        time.sleep(config.POLL_INTERVAL_SEC)
        except psycopg.errors.UndefinedTable:
            log.info("waiting for database migrations (web applies them on start)")
            time.sleep(3)
        except psycopg.OperationalError as e:
            log.warning("db connection error: %s; retrying", type(e).__name__)
            time.sleep(3)
    log.info("worker stopped")


if __name__ == "__main__":
    sys.exit(main())
