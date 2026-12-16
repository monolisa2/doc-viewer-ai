"""변환기 서비스. network_mode: none 컨테이너에서 실행한다(업로드 파일은 신뢰할 수 없는 입력).
JOBS_DIR/<job>/request.json 을 집어 LibreOffice(DOCX·XLSX → PDF), rhwp(HWP·HWPX 텍스트 추출),
텍스트 추출(app.extract_job: PDF·XLSX·HWPX XML·HWP OLE, 스캔 쪽 OCR=tesseract)을 돌리고
result.json 을 남긴다. 작업마다 타임아웃(기본 120초)을 걸고, 넘으면 프로세스 그룹을 통째로 죽인다."""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

JOBS_DIR = Path(os.environ.get("JOBS_DIR", "/data/jobs"))
HWP_SCRIPT = Path(__file__).resolve().parent.parent / "hwp" / "extract.mjs"

# LibreOffice 사용자 프로필: 매크로 실행 금지(보안 수준 최고 + 매크로 비활성화), 외부 링크 갱신 안 함.
LO_REGISTRY = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="DisableMacrosExecution" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="BlockUntrustedRefererLinks" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Calc/Content/Update"><prop oor:name="Link" oor:op="fuse"><value>2</value></prop></item>
<item oor:path="/org.openoffice.Office.Writer/Content/Update"><prop oor:name="Link" oor:op="fuse"><value>2</value></prop></item>
</oor:items>
"""


def log(msg: str):
    print(f"[converter] {msg}", flush=True)


def run(cmd: list[str], timeout: int, cwd: Path, stdout=None, env: dict | None = None) -> int:
    """새 프로세스 그룹으로 실행하고, 시간이 넘으면 그룹 전체를 죽인다."""
    proc = subprocess.Popen(cmd, cwd=cwd, stdout=stdout or subprocess.DEVNULL, stderr=subprocess.PIPE,
                            start_new_session=True, env=env)
    try:
        _, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        raise TimeoutError
    if proc.returncode != 0:
        log(f"{cmd[0]} exit {proc.returncode}: {err.decode(errors='replace')[-300:]}")
    return proc.returncode


def office_to_pdf(job: Path, inp: Path, timeout: int) -> dict:
    with tempfile.TemporaryDirectory(prefix="lo-") as profile:
        user = Path(profile) / "user"
        user.mkdir(parents=True)
        (user / "registrymodifications.xcu").write_text(LO_REGISTRY)
        out = job / "out"
        out.mkdir(exist_ok=True)
        try:
            run(["soffice", f"-env:UserInstallation=file://{profile}", "--headless", "--invisible", "--norestore",
                 "--nologo", "--nodefault", "--nolockcheck", "--convert-to", "pdf", "--outdir", str(out), str(inp)],
                timeout, job)
        except TimeoutError:
            return {"ok": False, "error": f"PDF 변환이 {timeout}초 안에 끝나지 않았습니다."}
    pdf = out / (inp.stem + ".pdf")
    if not pdf.exists() or pdf.stat().st_size == 0:
        return {"ok": False, "error": "PDF로 변환하지 못했습니다. 파일이 손상되었거나 암호가 걸려 있을 수 있습니다."}
    return {"ok": True, "output": str(pdf.relative_to(job))}


def hwp_extract(job: Path, inp: Path, timeout: int) -> dict:
    out = job / "hwp.json"
    with out.open("wb") as f:
        try:
            code = run(["node", str(HWP_SCRIPT), str(inp)], timeout, job, stdout=f)
        except TimeoutError:
            return {"ok": False, "error": f"한글 문서 분석이 {timeout}초 안에 끝나지 않았습니다."}
    if code != 0:
        return {"ok": False, "error": "rhwp로 한글 문서를 읽지 못했습니다."}
    return {"ok": True, "output": out.name}


def extract(job: Path, inp: Path, req: dict, timeout: int) -> dict:
    """신뢰할 수 없는 파일의 텍스트 추출(pymupdf·openpyxl·XML·OLE)을 하위 프로세스로 돌린다."""
    kind = str(req.get("kind", ""))
    args = [sys.executable, "-m", "app.extract_job", kind, str(inp)]
    if req.get("pdf"):
        pdf = (job / req["pdf"]).resolve()
        if job.resolve() not in pdf.parents:
            return {"ok": False, "error": "잘못된 작업 요청"}
        args.append(str(pdf))
    env = dict(os.environ)
    if isinstance(req.get("ocr"), dict):  # 워커가 정한 OCR 옵션(언어·해상도 등)
        allowed = {"lang", "dpi", "psm", "max_pages", "page_timeout", "min_chars"}
        env["EXTRACT_OCR"] = json.dumps({k: v for k, v in req["ocr"].items() if k in allowed})
    env.setdefault("OMP_THREAD_LIMIT", "2")  # tesseract 스레드 상한
    out = job / "extract.json"
    with out.open("wb") as f:
        try:
            code = run(args, timeout, Path(__file__).resolve().parent.parent, stdout=f, env=env)
        except TimeoutError:
            return {"ok": False, "error": f"문서 분석이 {timeout}초 안에 끝나지 않았습니다."}
    if code != 0:
        return {"ok": False, "error": "문서를 읽지 못했습니다. 파일이 손상되었을 수 있습니다."}
    try:
        res = json.loads(out.read_text())
    except ValueError:
        return {"ok": False, "error": "문서를 읽지 못했습니다. 파일이 손상되었을 수 있습니다."}
    if not res.get("ok"):
        return {"ok": False, "error": res.get("error") or "문서를 읽지 못했습니다."}
    return {"ok": True, "output": out.name}


def handle(job: Path):
    req = json.loads((job / "request.claimed").read_text())
    inp = (job / req["input"]).resolve()
    if job.resolve() not in inp.parents:
        res = {"ok": False, "error": "잘못된 작업 요청"}
    elif req["op"] == "office_to_pdf":
        res = office_to_pdf(job, inp, int(req.get("timeout", 120)))
    elif req["op"] == "hwp_extract":
        res = hwp_extract(job, inp, int(req.get("timeout", 120)))
    elif req["op"] == "extract":
        res = extract(job, inp, req, int(req.get("timeout", 120)))
    else:
        res = {"ok": False, "error": "알 수 없는 작업"}
    tmp = job / "result.json.tmp"
    tmp.write_text(json.dumps(res, ensure_ascii=False))
    tmp.rename(job / "result.json")
    log(f"job {job.name} {req['op']} -> {'ok' if res['ok'] else 'failed'}")


def main():
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    log(f"watching {JOBS_DIR}")
    while True:
        did = False
        for req in sorted(JOBS_DIR.glob("*/request.json")):
            job = req.parent
            try:
                req.rename(job / "request.claimed")  # 원자적으로 집는다
            except FileNotFoundError:
                continue
            did = True
            try:
                handle(job)
            except Exception as e:  # 다음 작업은 계속 처리한다
                log(f"job {job.name} crashed: {type(e).__name__}")
                (job / "result.json").write_text(json.dumps({"ok": False, "error": "변환기 내부 오류"}))
        # 워커가 치우지 못한(예: 워커 재시작) 1시간 지난 작업 디렉터리를 정리한다.
        now = time.time()
        for d in JOBS_DIR.iterdir():
            if d.is_dir() and now - d.stat().st_mtime > 3600:
                shutil.rmtree(d, ignore_errors=True)
        if not did:
            time.sleep(0.5)


if __name__ == "__main__":
    sys.exit(main())
