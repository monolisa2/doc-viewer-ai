"""녹음 받아쓰기. 음성 파일을 이 PC 안에서 글로 바꾼다(Whisper small, faster-whisper). 소리는 PC 밖으로 나가지 않는다.

모델(약 460MB)은 처음 쓸 때 한 번 내려받아 데이터 폴더에 둔다. 소리는 함께 들어 있는 FFmpeg 로 푼다.
"""
from __future__ import annotations

import subprocess
import sys
import threading
import time
import types
import urllib.request
import wave
from pathlib import Path

MODEL_URL = "https://huggingface.co/Systran/faster-whisper-small/resolve/main/"
MODEL_FILES = ["config.json", "tokenizer.json", "vocabulary.txt", "model.bin"]
AUDIO_EXT = (".mp3", ".m4a", ".wav", ".aac", ".ogg", ".opus", ".flac", ".wma", ".amr", ".3gp", ".webm", ".mp4", ".mov", ".mkv")
MAX_SECONDS = 4 * 3600


class SpeechError(Exception):
    pass


def stamp(sec: float) -> str:
    s = int(sec)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


class Speech:
    def __init__(self, data_dir: Path, ffmpeg, on_done=None):
        self.dir = data_dir / "whisper-small"
        self.work = data_dir / "speech"
        self.ffmpeg = ffmpeg            # 함수: FFmpeg 실행 파일 경로(없으면 None)
        self.on_done = on_done          # 함수(이름, 글, 길이초) → 결과(메모 번호 등)
        self.status = {"state": "idle", "pct": 0, "name": "", "error": "", "result": None, "rec": False, "recSec": 0}
        self.lock = threading.Lock()
        self.model = None
        self._rec_stop = threading.Event()
        self._rec_thread = None

    def busy(self) -> bool:
        return self.status["state"] in ("download", "load", "work")

    def has_model(self) -> bool:
        return all((self.dir / f).is_file() for f in MODEL_FILES)

    # ───────── 모델
    def _download(self):
        st = self.status
        self.dir.mkdir(parents=True, exist_ok=True)
        sizes = {"model.bin": 484_000_000}
        done = 0
        total = sum(sizes.get(f, 1_000_000) for f in MODEL_FILES)
        for f in MODEL_FILES:
            dst = self.dir / f
            if dst.is_file():
                done += sizes.get(f, 1_000_000)
                continue
            tmp = dst.with_suffix(dst.suffix + ".part")
            try:
                with urllib.request.urlopen(urllib.request.Request(MODEL_URL + f, headers={"User-Agent": "moa"}), timeout=60) as r, open(tmp, "wb") as out:
                    while True:
                        buf = r.read(1024 * 256)
                        if not buf:
                            break
                        out.write(buf)
                        done += len(buf)
                        st["pct"] = min(99, int(done * 100 / total))
            except OSError:
                tmp.unlink(missing_ok=True)
                raise SpeechError("받아쓰기에 필요한 파일을 내려받지 못했습니다. 인터넷 연결을 확인해 주세요(처음 한 번만 필요합니다).") from None
            tmp.replace(dst)

    def _load(self):
        if self.model is None:
            sys.modules.setdefault("av", types.ModuleType("av"))     # 소리는 FFmpeg 로 직접 풀기 때문에 PyAV 는 쓰지 않는다
            try:
                from faster_whisper import WhisperModel
                self.model = WhisperModel(str(self.dir), device="cpu", compute_type="int8")
            except Exception as e:
                raise SpeechError(f"받아쓰기 엔진을 켜지 못했습니다({type(e).__name__}).") from None
        return self.model

    # ───────── 받아쓰기
    def start(self, path: Path, name: str, keep: bool = False) -> dict:
        with self.lock:
            if self.busy():
                return {"ok": False, "error": "앞의 녹음을 받아쓰는 중입니다."}
            if not self.ffmpeg():
                return {"ok": False, "error": "소리를 푸는 부분(FFmpeg)이 없어 받아쓸 수 없습니다."}
            self.status.update(state="download" if not self.has_model() else "load", pct=0, name=name, error="", result=None)
        threading.Thread(target=self._run, args=(path, name, keep), daemon=True).start()
        return {"ok": True}

    def _run(self, path: Path, name: str, keep: bool):
        st = self.status
        raw = self.work / f"{int(time.time() * 1000)}.f32"
        try:
            import numpy as np
            if not self.has_model():
                self._download()
            st.update(state="load", pct=0)
            model = self._load()
            self.work.mkdir(parents=True, exist_ok=True)
            r = subprocess.run([self.ffmpeg(), "-v", "error", "-nostdin", "-y", "-i", str(path), "-t", str(MAX_SECONDS), "-vn", "-f", "f32le", "-ac", "1", "-ar", "16000", str(raw)],
                               capture_output=True, timeout=1800, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if r.returncode != 0 or not raw.is_file() or raw.stat().st_size < 16000:
                raise SpeechError("소리를 읽지 못했습니다. 녹음 파일이 맞는지 확인해 주세요.")
            audio = np.memmap(raw, dtype=np.float32, mode="r")
            dur = len(audio) / 16000
            st.update(state="work", pct=0)
            segs, _info = model.transcribe(audio, language="ko", vad_filter=True, beam_size=5, condition_on_previous_text=False)
            lines, last = [], -999.0
            for s in segs:
                t = s.text.strip()
                if not t:
                    continue
                if s.start - last >= 30 or not lines:       # 30초마다 시각을 적어 긴 녹음에서도 자리를 찾기 쉽게
                    lines.append(f"[{stamp(s.start)}] {t}")
                    last = s.start
                else:
                    lines[-1] += " " + t
                st["pct"] = min(99, int(s.end * 100 / dur)) if dur else 0
            del audio
            text = "\n".join(lines)
            if not text:
                raise SpeechError("말소리를 찾지 못했습니다.")
            st.update(state="done", pct=100, result=self.on_done(name, text, dur) if self.on_done else {"text": text})
        except SpeechError as e:
            st.update(state="error", error=str(e))
        except Exception as e:
            st.update(state="error", error=f"받아쓰지 못했습니다({type(e).__name__}).")
        finally:
            raw.unlink(missing_ok=True)
            if not keep:
                Path(path).unlink(missing_ok=True)

    # ───────── 이 PC의 마이크로 녹음
    def rec_start(self, out: Path) -> dict:
        if self.status["rec"]:
            return {"ok": False, "error": "이미 녹음하고 있습니다."}
        try:
            import soundcard as sc
            mic = sc.default_microphone()
            if mic is None:
                raise RuntimeError
        except Exception:
            return {"ok": False, "error": "마이크를 찾지 못했습니다. 마이크가 연결되어 있고 Windows 설정에서 켜져 있는지 확인해 주세요."}
        out.parent.mkdir(parents=True, exist_ok=True)
        self._rec_stop.clear()
        self.status.update(rec=True, recSec=0)
        self._rec_path = out

        def run():
            import numpy as np
            t0 = time.time()
            try:
                with wave.open(str(out), "wb") as w, mic.recorder(samplerate=16000, channels=1) as r:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(16000)
                    while not self._rec_stop.is_set() and time.time() - t0 < MAX_SECONDS:
                        d = r.record(numframes=8000)
                        w.writeframes((np.clip(d[:, 0], -1, 1) * 32767).astype("<i2").tobytes())
                        self.status["recSec"] = int(time.time() - t0)
            except Exception:
                self.status["error"] = "녹음하다가 멈췄습니다."
            self.status["rec"] = False
        self._rec_thread = threading.Thread(target=run, daemon=True)
        self._rec_thread.start()
        return {"ok": True}

    def rec_stop(self) -> Path | None:
        if not self._rec_thread:
            return None
        self._rec_stop.set()
        self._rec_thread.join(15)
        self._rec_thread = None
        p = self._rec_path
        return p if p.is_file() and p.stat().st_size > 16000 else None
