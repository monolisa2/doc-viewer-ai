"""형식 변환 작업(conversions 테이블). 문서 처리와 같은 방식으로 queued 를 하나씩 집어
변환기 컨테이너에 맡기고, 결과 파일을 저장소에 둔다. 결과는 24시간 뒤 지운다."""
import logging
import posixpath
import shutil

from . import config
from .convert_client import run_job
from .errors import UserFacingError
from .storage import get_storage

log = logging.getLogger("worker.convert")
KEEP_HOURS = 24

CLAIM_SQL = """
UPDATE conversions SET status = 'processing', started_at = now(), attempts = attempts + 1, error = NULL
WHERE id = (
  SELECT id FROM conversions WHERE status = 'queued'
  ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1
)
RETURNING id, source_type, target_type, source_path, attempts
"""

RECOVER_SQL = """
UPDATE conversions SET
  status = CASE WHEN attempts >= %(max)s THEN 'failed' ELSE 'queued' END,
  error  = CASE WHEN attempts >= %(max)s THEN '변환 중 여러 번 중단되어 실패로 표시했습니다.' ELSE NULL END
WHERE status = 'processing' AND started_at < now() - make_interval(mins => %(mins)s)
"""


def conv_prefix(source_path: str) -> str:
    """변환 폴더. 회원은 {userId}/conversions/{id}, 비회원은 guests/{guestId}/conversions/{id}."""
    prefix = posixpath.dirname(source_path)
    if "/conversions/" not in prefix or ".." in prefix.split("/"):
        raise ValueError("bad conversion path")
    return prefix


def run_once(conn) -> bool:
    with conn.transaction():
        c = conn.execute(CLAIM_SQL).fetchone()
    if not c:
        return False
    log.info("conversion %s: %s -> %s", c["id"], c["source_type"], c["target_type"])
    st = get_storage()
    try:
        data = st.read(c["source_path"])
        res = run_job("convert", data, c["source_type"], params={"target": c["target_type"]})
        try:
            key = f"{conv_prefix(c['source_path'])}/result.{c['target_type']}"
            st.put_file(key, res.output)
            size = res.output.stat().st_size
        finally:
            res.cleanup()
        n = conn.execute(
            "UPDATE conversions SET status = 'ready', result_path = %s, result_bytes = %s, finished_at = now() "
            "WHERE id = %s AND status = 'processing'",
            (key, size, c["id"]),
        ).rowcount
    except Exception as e:
        msg = str(e) if isinstance(e, UserFacingError) else "변환하는 중 오류가 발생했습니다."
        log.warning("conversion %s failed: %s", c["id"], msg if isinstance(e, UserFacingError) else type(e).__name__)
        n = conn.execute(
            "UPDATE conversions SET status = 'failed', error = %s, finished_at = now() WHERE id = %s",
            (msg, c["id"]),
        ).rowcount
    if n == 0:  # 변환 중에 사용자가 지웠거나 탈퇴했다
        shutil.rmtree(st.path(conv_prefix(c["source_path"])), ignore_errors=True)
    else:
        # 원본은 변환이 끝나면 필요 없으므로 바로 지운다.
        st.delete(c["source_path"])
    return True


def housekeeping(conn):
    """멈춘 작업 되살리기 + 오래된 변환 결과 지우기."""
    conn.execute(RECOVER_SQL, {"max": config.MAX_ATTEMPTS, "mins": config.STUCK_AFTER_MIN})
    old = conn.execute(
        "DELETE FROM conversions WHERE created_at < now() - make_interval(hours => %s) RETURNING source_path",
        (KEEP_HOURS,),
    ).fetchall()
    for r in old:
        try:
            shutil.rmtree(get_storage().path(conv_prefix(r["source_path"])), ignore_errors=True)
        except ValueError:
            pass
    conn.execute("DELETE FROM guest_usage WHERE date < current_date - 2")
    if old:
        log.info("removed %d expired conversions", len(old))
