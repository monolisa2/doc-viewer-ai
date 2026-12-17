"""모아 허브 연결: 나만 쓰는 서버(hub/)에 로그인해서
- AI는 허브가 가진 키로 쓰고(이 PC에는 키를 두지 않음),
- 메모·녹음·회의록을 전화기와 다른 PC에 맞춘다.

허브 주소와 기기 열쇠(token)는 keys.bin(DPAPI)에 둔다. 색인 DB에는 넣지 않는다.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

UA = "Moa-PC/1"                    # 이름 없는 요청은 Cloudflare 가 막는다
GROUPS = {"rec": "녹음", "minutes": "회의록", "summary": "요약", "todo": "할 일", "talk": "화자 구분", "photo": "사진 글자"}
AUDIO_EXT = {"audio/mp4": ".m4a", "audio/webm": ".webm", "audio/mpeg": ".mp3", "audio/wav": ".wav", "audio/ogg": ".ogg", "audio/x-m4a": ".m4a"}


class HubError(Exception):
    pass


def norm_url(u: str) -> str:
    u = (u or "").strip().rstrip("/")
    if u and not u.startswith(("http://", "https://")):
        u = "https://" + u
    return u


class Hub:
    def __init__(self, store, keys, data_dir: Path, on_new=None):
        self.store, self.keys, self.dir = store, keys, Path(data_dir) / "hub"
        self.on_new = on_new             # 다른 기기에서 녹음·회의록이 오면 알린다
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.last = 0.0
        self.error = ""

    # ───────── 연결
    def conf(self) -> dict | None:
        try:
            d = json.loads(self.keys.get("hub") or "null")
        except ValueError:
            return None
        return d if isinstance(d, dict) and d.get("tok") and d.get("url") else None

    def status(self) -> dict:
        c = self.conf()
        return {"connected": bool(c), "url": (c or {}).get("url") or self.store.get("hub_url", "") or "", "last": self.last, "error": self.error}

    def _req(self, method: str, url: str, body=None, tok: str | None = None, ctype: str = "application/json", timeout: float = 60, raw: bool = False):
        data = body if isinstance(body, (bytes, type(None))) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        h = {"User-Agent": UA}
        if data is not None:
            h["Content-Type"] = ctype
        if tok:
            h["Authorization"] = "Bearer " + tok
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data, h, method=method), timeout=timeout) as r:
                b = r.read(300 * 1024 * 1024)
                return b if raw else json.loads(b or b"null")
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read(65536) or b"{}").get("error")
            except ValueError:
                msg = None
            if e.code == 401 and tok:
                self.keys.set("hub", "")          # 허브에서 이 기기를 끊었다
            raise HubError(msg or f"허브가 오류를 돌려줬습니다({e.code}).") from None
        except (urllib.error.URLError, OSError, ValueError):
            raise HubError("허브에 연결하지 못했습니다. 주소와 인터넷 연결을 확인해 주세요.") from None

    def api(self, method: str, path: str, body=None, **kw):
        c = self.conf()
        if not c:
            raise HubError("모아 허브에 연결되어 있지 않습니다.")
        return self._req(method, c["url"] + path, body, tok=c["tok"], **kw)

    def connect(self, url: str, password: str, code: str = "", deepseek: str = "", name: str = "PC") -> dict:
        url = norm_url(url)
        if not url or not password:
            return {"ok": False, "error": "허브 주소와 비밀번호를 넣어 주세요."}
        try:
            hello = self._req("GET", url + "/api/hello", timeout=20)
            if not isinstance(hello, dict) or hello.get("hub") != "moa":
                return {"ok": False, "error": "이 주소에서 모아 허브를 찾지 못했습니다."}
            if hello.get("ready"):
                d = self._req("POST", url + "/api/login", {"password": password, "name": name}, timeout=20)
            elif not code:
                return {"ok": False, "first": True, "error": "처음 한 번 설정이 필요합니다. 설정 코드와 DeepSeek 키를 넣어 주세요."}
            else:
                d = self._req("POST", url + "/api/setup", {"code": code, "password": password, "deepseek": deepseek, "name": name}, timeout=20)
        except HubError as e:
            return {"ok": False, "error": str(e)}
        self.keys.set("hub", json.dumps({"url": url, "tok": d["token"], "device": d["device"]}))
        self.store.set("hub_url", url)
        self.store.set("hub_since", "0")
        self.store.x("UPDATE notes SET dirty = 1")          # 이 PC의 메모도 허브에 올린다
        self.error = ""
        self.kick()
        return {"ok": True, **self.status()}

    def disconnect(self) -> dict:
        c = self.conf()
        if c:
            try:
                self._req("DELETE", c["url"] + f"/api/devices/{c['device']}", tok=c["tok"], timeout=10)
            except HubError:
                pass
        self.keys.set("hub", "")
        return {"ok": True, **self.status()}

    # ───────── 맞추기
    def sync(self) -> dict:
        with self.lock:
            if not self.conf():
                return {"ok": False, "error": "모아 허브에 연결되어 있지 않습니다."}
            try:
                for t in self.store.hub_tombs():
                    self.api("PUT", f"/api/notes/{t['uid']}", {"deleted": 1, "updated": int(t["at"] * 1000)})
                    self.store.hub_tomb_done(t["uid"])
                for n in self.store.hub_dirty():
                    self.api("PUT", f"/api/notes/{n['uid']}", {"title": n["title"], "body": n["body"], "grp": n["grp"], "kind": n["kind"] or "text", "src": n["src"],
                                                               "created": int(n["created"] * 1000), "updated": int(n["updated"] * 1000)})
                    self.store.hub_clean(n["uid"], n["updated"])
                since = int(self.store.get("hub_since", "0") or 0)
                first, new = since == 0, []
                while True:
                    d = self.api("GET", f"/api/notes?since={since}")
                    for r in d.get("notes") or []:
                        what, nid = self.store.hub_merge(r, GROUPS)
                        if what == "new" and not first and r.get("kind") in ("rec", "minutes", "summary"):
                            new.append({"id": nid, "title": r.get("title") or "", "kind": r.get("kind")})
                        since = max(since, int(r.get("srv") or 0))
                    if not d.get("more"):
                        break
                self.store.set("hub_since", str(since))
                self.last, self.error = time.time(), ""
                if new and self.on_new:
                    self.on_new(new)
                return {"ok": True, "new": len(new), **self.status()}
            except HubError as e:
                self.error = str(e)
                return {"ok": False, "error": str(e), **self.status()}

    def kick(self):
        self.wake.set()

    def loop(self):
        while True:
            if self.wake.wait(30):
                self.wake.clear()
                time.sleep(1.5)            # 잇달아 고치는 동안은 모았다가 한 번에
            if self.conf():
                try:
                    self.sync()
                except Exception:          # 맞추기가 실패해도 프로그램은 계속
                    pass

    def audio(self, uid: str) -> tuple[Path, str] | None:
        """전화기에서 올린 녹음을 받아 둔다(한 번만)."""
        r = self.store.q("SELECT hub_audio FROM notes WHERE uid = ?", (uid,))
        mime = (r[0]["hub_audio"] if r else "") or ""
        if not mime:
            return None
        p = self.dir / f"{uid}{AUDIO_EXT.get(mime.split(';')[0].strip(), '.bin')}"
        if not p.exists():
            data = self.api("GET", f"/api/notes/{uid}/audio", raw=True, timeout=600)
            self.dir.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(p)
        return p, mime.split(";")[0].strip()
