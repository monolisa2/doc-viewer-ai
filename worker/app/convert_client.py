"""워커 → 변환기(converter) 요청. 변환기는 네트워크가 없는 별도 컨테이너이고,
공유 디렉터리(JOBS_DIR)에 작업 파일을 두는 방식으로만 주고받는다."""
import json
import shutil
import time
import uuid
from pathlib import Path

from . import config
from .errors import UserFacingError


class ConvertResult:
    def __init__(self, job_dir: Path, output: Path | None):
        self.job_dir = job_dir
        self.output = output

    def cleanup(self):
        shutil.rmtree(self.job_dir, ignore_errors=True)


def run_job(op: str, data: bytes, ext: str, timeout: int | None = None, *, params: dict | None = None,
            extra_files: dict[str, bytes] | None = None) -> ConvertResult:
    """op: office_to_pdf | hwp_extract | extract | convert(params={"target": ...}). 입력 바이트를 작업 디렉터리에 두고 결과를 기다린다.
    extract 는 params={"kind": ..., "pdf": <extra_files 의 이름>} 를 함께 보낸다."""
    timeout = timeout or config.CONVERT_TIMEOUT_SEC
    job_dir = Path(config.JOBS_DIR) / uuid.uuid4().hex
    job_dir.mkdir(parents=True)
    (job_dir / f"input.{ext}").write_bytes(data)
    for name, content in (extra_files or {}).items():
        (job_dir / Path(name).name).write_bytes(content)
    tmp = job_dir / "request.json.tmp"
    tmp.write_text(json.dumps({**(params or {}), "op": op, "input": f"input.{ext}", "timeout": timeout}))
    tmp.rename(job_dir / "request.json")

    # 형식 변환은 여러 단계(예: 한글 → PDF → 워드)를 거칠 수 있어 단계 수만큼 더 기다린다.
    deadline = time.monotonic() + timeout * (3 if op == "convert" else 1) + 30  # 변환기 대기열 여유
    result_path = job_dir / "result.json"
    while time.monotonic() < deadline:
        if result_path.exists():
            res = json.loads(result_path.read_text())
            if not res.get("ok"):
                shutil.rmtree(job_dir, ignore_errors=True)
                raise UserFacingError(res.get("error") or "문서 변환에 실패했습니다.")
            return ConvertResult(job_dir, job_dir / res["output"])
        time.sleep(0.3)
    shutil.rmtree(job_dir, ignore_errors=True)
    raise UserFacingError("문서 변환 시간이 초과되었습니다(변환기가 응답하지 않음).")
