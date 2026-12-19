"""질문으로 찾기. 두 가지 신호를 섞는다(AI 토큰 없음, 모두 이 PC에서 계산).

1) 키워드: 질문에서 조사·물음말을 뺀 낱말이 조각 글(공백 제거)에 들어 있는지. 3글자 이상은 FTS5 trigram,
   2글자는 LIKE 로 찾는다.
2) 뜻: 내장 모델로 만든 질문 벡터와 조각 벡터의 유사도. "월급날"로 물어도 "급여 지급일"을 찾는다.

결과는 파일별로 묶고, 가장 관련 높은 문장 몇 개를 뽑아 "정리"로 보여 준다.
"""
from __future__ import annotations

import math
import re
import threading
import time
from dataclasses import dataclass

import numpy as np

from .embed import Embedder
from .store import Store, flatten

# 질문 끝에 자주 붙는 조사·어미(긴 것부터 비교)
JOSA = sorted("""은 는 이 가 을 를 에 에서 에게 의 로 으로 와 과 도 만 까지 부터 이야 야 요 이에요 예요 인가요 인지 이랑 랑
한테 께 보다 처럼 마다 이나 나 든지 라도 이라도 입니다 이다 했나 했지 했어 됐나 했던""".split(), key=len, reverse=True)
STOP = set("""언제 어디 어떻게 무엇 뭐 뭔가 뭐야 누가 누구 왜 얼마 얼마나 몇 어느 어떤 알려줘 알려 찾아줘 찾아 정리 정리해줘 관련
내용 대해 대한 있는 있어 있나 있나요 해줘 주세요 좀 그 이 저 것 거 수 등 및 또는 그리고 the a an of to in is""".split())


def terms_of(query: str) -> list[str]:
    out = []
    for w in re.findall(r"[0-9A-Za-z가-힣]+", query):
        w = w.lower()
        if w in STOP:
            continue
        for _ in range(2):  # "언제까지야" → "언제까지" → "언제"처럼 겹친 조사도 뗀다
            if w in STOP:
                break
            for j in JOSA:
                if len(w) > len(j) + 1 and w.endswith(j):
                    w = w[: -len(j)]
                    break
            else:
                break
        if w in STOP or len(w) < 2 and not w.isdigit():
            continue
        if w not in out:
            out.append(w)
    return out[:8]


_SENT = re.compile(r"(?<=[^\d\s][.!?。])\s+")  # "1. 개요"의 번호 뒤에서는 끊지 않는다


def _is_row(l: str) -> bool:
    return " | " in l or l.endswith(" |")


def sentences(text: str) -> list[str]:
    """줄을 문장으로 나눈다.
    - 짧은 제목 줄("제3조(계약기간)")은 다음 줄과 붙여 내용이 같이 보이게 한다.
    - 표는 첫 행을 머리글로 보고, 나머지 행을 "머리글 값, 머리글 값" 문장으로 바꾼다(머리글 행만은 버림)."""
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    out: list[str] = []
    carry = ""
    header: list[str] | None = None
    for l in lines:
        if _is_row(l):
            cells = [c.strip() for c in l.split("|")]
            if header is None:
                header = cells
                continue
            pairs = [f"{h} {v}" if h and v and h != v else v for h, v in zip(header + [""] * len(cells), cells) if v]
            row = ", ".join(pairs)
            out.append(f"{carry} {row}".strip() if carry else row)
            continue
        header = None
        if carry:
            l = f"{carry} {l}"
            carry = ""
        if len(l) < 30 and not l.endswith((".", "다", "요")) or re.fullmatch(r"제\s*\d+\s*[조장절].{0,25}", l):
            carry = l
            continue
        out += [x.strip() for x in _SENT.split(l) if len(x.strip()) >= 8]
    if carry:
        out.append(carry)
    return [x for x in out if len(x) >= 8]


# 질문이 무엇을 묻는지(날짜·금액·수량)에 따라, 그런 값이 들어 있는 문장을 조금 더 쳐 준다.
_ASK = [
    (re.compile(r"언제|며칠|몇\s*일|날짜|기간|기한|일정|시기|마감|까지"), re.compile(r"\d+\s*(?:년|월|일)(?!\s*(?:마다|동안|간|이내|이상|이하|분|치))|\d{1,2}\s*시(?!간)|\d{4}\s*[.\-/]\s*\d{1,2}|매월|매주|매년")),
    (re.compile(r"얼마|금액|비용|가격|예산|매출|급여|연봉|단가|수수료"), re.compile(r"\d[\d,.]*\s*(?:원|만|억|천|%|퍼센트)|[₩$]\s*\d|\d{7,}")),
    (re.compile(r"몇\s*(명|개|건|번|회|곳|시간)|인원|수량|횟수"), re.compile(r"\d+\s*(?:명|개|건|번|회|곳|시간)")),
]


_WORDY = re.compile(r"[\d\s,.%~\-|/()]|년|월|일|이상|이하|미만|초과")


def answer_bonus(query: str, sentence: str) -> float:
    """묻는 종류의 값이 문장에 많이 들어 있을수록 조금 더(0.15~0.35)."""
    for ask, has in _ASK:
        if ask.search(query):
            n = len(has.findall(sentence))
            if n:
                return 0.15 + 0.05 * min(n, 4)
    return 0.0


def rescale(sim):
    """e5 유사도(대략 0.78=무관, 0.90=거의 같은 뜻)를 0~1로 편다."""
    return np.clip((sim - 0.78) / 0.12, 0.0, 1.0)


@dataclass
class Hit:
    chunk_id: int
    file_id: int
    score: float
    vec: float
    kw: float


# 화면의 종류 단추 하나가 여러 형식을 묶는다.
KIND_GROUPS = {
    "hwp": {"hwp", "hwpx"}, "word": {"docx", "doc"}, "excel": {"xlsx", "xls"}, "ppt": {"pptx", "ppt"},
    "mail": {"mail"}, "image": {"image"}, "txt": {"txt", "html"}, "pdf": {"pdf"},
}


BLOCK = 65536   # 한 번에 견주는 벡터 수


class Searcher:
    def __init__(self, store: Store, embedder: Embedder | None):
        self.store = store
        self.embedder = embedder
        self._lock = threading.Lock()
        self._n = 0                    # 들고 있는 벡터 수
        self._seq = 0                  # 어디까지 읽었는지(eseq)
        self._removed_at = -1
        self._pos: dict[int, int] = {}  # 조각 id → 줄 번호
        self._ids = np.zeros(0, np.int64)
        self._mat = np.zeros((0, 384), np.float16)
        self._total = (0.0, 1)         # (잰 때, 조각 수)

    def _load(self):
        """조각 벡터를 메모리에 둔다. 지난번 이후에 붙은 벡터만 더 읽고, 지워진 것이 많이 쌓이면 새로 짠다.
        메모리를 아끼려고 16비트로 들고 있다(조각 하나에 768바이트)."""
        with self._lock:
            self._load_locked()

    def _load_locked(self):
        st = self.store
        if self._removed_at < 0 or st.removed - self._removed_at > max(2000, self._n // 5):
            self._n, self._seq, self._removed_at, self._pos = 0, 0, st.removed, {}
        if self._seq >= st.eseq:
            return
        rows = st.q("SELECT id, file_id, emb, eseq FROM chunks WHERE eseq > ? ORDER BY eseq", (self._seq,))
        need = self._n + len(rows)
        if need > len(self._ids):
            cap = max(need, int(len(self._ids) * 1.5), 1024)
            self._ids = np.resize(self._ids, cap)
            mat = np.zeros((cap, 384), np.float16)
            mat[:self._n] = self._mat[:self._n]
            self._mat = mat
        for r in rows:
            i = self._pos.get(r["id"])
            if i is None:
                i = self._pos[r["id"]] = self._n
                self._n += 1
            self._ids[i] = r["id"]
            self._mat[i] = np.frombuffer(r["emb"], np.float16)
            self._seq = r["eseq"]

    def _sims(self, qv: np.ndarray) -> np.ndarray:
        out = np.empty(self._n, np.float32)
        for i in range(0, self._n, BLOCK):
            out[i:i + BLOCK] = self._mat[i:min(i + BLOCK, self._n)].astype(np.float32) @ qv
        return out

    def _keyword(self, terms: list[str]) -> tuple[dict[int, float], dict[int, set], dict[str, int]]:
        """(조각 id → 키워드 점수(낱말마다 드물수록 높게), 조각 id → 그 조각에 든 낱말들, 낱말 → 든 조각 수).
        뒤의 둘은 AI 에게 줄 조각을 고를 때 쓴다."""
        if not terms:
            return {}, {}, {}
        if time.time() - self._total[0] > 20:
            self._total = (time.time(), max(self.store.q("SELECT count(*) AS n FROM chunks")[0]["n"], 1))
        total = self._total[1]
        scores: dict[int, float] = {}
        has: dict[int, set] = {}
        df: dict[str, int] = {}
        for t in terms:
            if len(t) >= 3:
                rows = self.store.q(
                    "SELECT rowid AS id, flat FROM chunks_fts WHERE chunks_fts MATCH ? LIMIT 2000", ('"' + t.replace('"', '""') + '"',))
            else:
                rows = self.store.q("SELECT id, flat FROM chunks WHERE flat LIKE ? LIMIT 2000", (f"%{t}%",))
            df[t] = len(rows)
            if not rows:
                continue
            idf = math.log(1 + total / len(rows))
            for r in rows:
                tf = r["flat"].count(t)
                scores[r["id"]] = scores.get(r["id"], 0) + (1 + math.log(max(tf, 1))) * idf
                has.setdefault(r["id"], set()).add(t)
        return scores, has, df

    def search(self, query: str, kind: str | None = None, limit_files: int = 20, since: float = 0, chunks: int = 0, summary: bool = True) -> dict:
        t0 = time.time()
        kinds = KIND_GROUPS.get(kind or "") or ({kind} if kind else None)
        query = query.strip()
        terms = terms_of(query)
        flat_terms = [flatten(t) for t in terms]
        self._load()

        # 뜻 점수
        vec_scores: dict[int, float] = {}
        qv = None
        if self.embedder and self._n and query:
            qv = self.embedder.encode([query], "query")[0]
            sims = rescale(self._sims(qv))
            k = min(self._n, 900 if (kinds or since) else 300)
            top = np.argpartition(-sims, k - 1)[:k]
            vec_scores = {int(self._ids[i]): float(sims[i]) for i in top if sims[i] > 0.2}

        kw, kw_has, kw_df = self._keyword(flat_terms)
        kw_max = max(kw.values(), default=0) or 1
        # 드문 낱말(사람 이름·고유한 말): 그 낱말이 든 조각은 점수가 낮아도 버리지 않는다
        total = self._total[1]
        rare = {t for t, n in kw_df.items() if 0 < n <= max(40, total * 0.02)}

        # 섞기: 뜻 유사도(0~1) 0.6 + 키워드(최고점 기준 0~1) 0.4. 키워드만 있는 조각은 유사도를 따로 계산.
        cand = set(vec_scores) | set(kw)
        if not cand:
            return self._result(query, terms, [], [], self._name_hits(flat_terms, kinds, since), t0)
        if qv is not None:
            missing = [c for c in kw if c not in vec_scores]
            for c in missing:
                i = self._pos.get(c)
                if i is not None:
                    vec_scores[c] = float(rescale(self._mat[i].astype(np.float32) @ qv))
        marks = ",".join("?" * len(cand))
        meta = {r["id"]: r for r in self.store.q(
            f"SELECT c.id, c.file_id, c.loc, c.text, c.emb IS NOT NULL AS has, f.path, f.name, f.kind, f.mtime, f.size FROM chunks c JOIN files f ON f.id = c.file_id "
            f"WHERE c.id IN ({marks})", list(cand))}
        hits = []
        for cid in cand:
            m = meta.get(cid)
            if m is None or (kinds and m["kind"] not in kinds) or m["mtime"] < since:
                continue
            v = max(vec_scores.get(cid, 0.0), 0.0) if m["has"] else 0.0
            k = kw.get(cid, 0.0) / kw_max
            # 모델이 없거나, 아직 뜻 벡터가 안 붙은 조각이면 낱말 점수만으로
            score = 0.6 * v + 0.4 * k if (qv is not None and m["has"]) else k * (0.8 if qv is not None else 1.0)
            anchored = bool(rare & kw_has.get(cid, set()))
            if score < 0.25 and not anchored:
                continue
            hits.append(Hit(cid, m["file_id"], max(score, 0.25) if anchored else score, v, k))
        hits.sort(key=lambda h: -h.score)

        # 파일별로 묶기
        files: dict[int, dict] = {}
        for h in hits:
            m = meta[h.chunk_id]
            f = files.get(h.file_id)
            if f is None:
                if len(files) >= limit_files:
                    continue
                f = files[h.file_id] = {
                    "id": h.file_id, "path": m["path"], "name": m["name"], "kind": m["kind"], "mtime": m["mtime"],
                    "size": m["size"], "score": 0.0, "snippets": [],
                }
            if len(f["snippets"]) < 3:
                f["snippets"].append({"loc": m["loc"], "text": snippet(m["text"], terms), "score": round(h.score, 3)})
            f["score"] += h.score if len(f["snippets"]) == 1 else h.score * 0.15
        ranked = sorted(files.values(), key=lambda f: -f["score"])
        favs = {r["path"] for r in self.store.q("SELECT path FROM favs")}
        for f in ranked:
            f["fav"] = f["path"] in favs

        # 정리 문장(찾기 시간의 대부분)은 화면이 결과를 먼저 그린 뒤 따로 받아 간다(summary_for). AI 에게는 필요 없다.
        if hits and not summary and not chunks:
            with self._lock:
                self._later = ((query, kind, since), qv, terms, hits[:10], {h.chunk_id: meta[h.chunk_id] for h in hits[:10]})
        summary = self._summary(query, qv, terms, hits[:10], meta) if hits and summary and not chunks else []
        res = self._result(query, terms, ranked, summary, self._name_hits(flat_terms, kinds, since), t0)
        if chunks:      # AI 에게 줄 조각: 글 전체와 위치
            res["chunks"] = [{"file_id": h.file_id, "name": meta[h.chunk_id]["name"], "loc": meta[h.chunk_id]["loc"], "text": meta[h.chunk_id]["text"]}
                             for h in self._for_ai(hits, kw_has, rare, flat_terms, chunks)]
        return res

    @staticmethod
    def _for_ai(hits: list[Hit], has: dict, rare: set, terms: list[str], n: int) -> list[Hit]:
        """AI 에게 줄 조각 고르기. 질문의 드문 낱말(사람 이름 등)이 든 조각이 있으면 그것부터, 질문 낱말을 많이 담은
        순서로 준다. 뜻만 비슷하고 그 낱말이 없는 조각(다른 사람의 문서 등)은 자리가 남을 때만 조금 붙인다."""
        if not rare:
            return hits[:n]
        anchored = [h for h in hits if rare & has.get(h.chunk_id, set())]
        if not anchored:
            return hits[:n]
        anchored.sort(key=lambda h: (-len(rare & has.get(h.chunk_id, set())), -len(set(terms) & has.get(h.chunk_id, set())), -h.score))
        pick = anchored[:n]
        others = [h for h in hits if h not in pick]
        room = n - len(pick) if len(pick) < 3 else min(2, n - len(pick))
        return pick + others[:max(room, 0)]

    def summary_for(self, query: str, kind: str | None = None, since: float = 0) -> list[dict]:
        """search(..., summary=False) 바로 뒤에 부른다. 같은 질문이면 찾아 둔 조각으로 정리 문장만 고른다."""
        query = query.strip()
        with self._lock:
            later = getattr(self, "_later", None)
        if later and later[0] == (query, kind, since):
            _, qv, terms, hits, meta = later
            return self._summary(query, qv, terms, hits, meta)
        return self.search(query, kind, since=since)["summary"]

    def _summary(self, query, qv, terms, hits, meta) -> list[dict]:
        """상위 조각의 문장 중 질문과 가장 가까운 문장을 골라 출처와 함께 돌려준다(뽑아 요약)."""
        cands = []
        top_chunk = hits[0].score or 1
        for h in hits:
            m = meta[h.chunk_id]
            for s in sentences(m["text"]):
                if len(_WORDY.sub("", s)) < 6:   # 숫자와 단위만 늘어선 줄(표의 한 줄 등)은 답이 되지 못한다
                    continue
                if len(s) > 300:
                    s = s[:300] + "…"
                cands.append((s, m, h.score / top_chunk))
        if not cands:
            return []
        # 같은 문장, 다른 문장에 통째로 들어 있는 짧은 문장(조각 겹침 때문에 생김)은 뺀다.
        flats = [flatten(s) for s, _, _ in cands]
        uniq, seen = [], set()
        for (s, m, rel), k in zip(cands, flats):
            if k in seen or any(k != o and k in o for o in flats):
                continue
            seen.add(k)
            uniq.append((s, m, rel))
        uniq = uniq[:60]
        flat_terms = [flatten(t) for t in terms]
        if qv is not None and self.embedder:
            sv = rescale(self.embedder.encode([s for s, _, _ in uniq]) @ qv)
        else:
            sv = np.zeros(len(uniq))
        scored = []
        for (s, m, rel), v in zip(uniq, sv):
            fs = flatten(s)
            frac = sum(1 for t in flat_terms if t in fs) / len(flat_terms) if flat_terms else 0
            # 문장 자체의 뜻 유사도 + 낱말 일치 + 그 문장이 들어 있던 조각의 검색 점수
            scored.append((float(v) + 0.35 * frac + 0.3 * rel + answer_bonus(query, s), s, m))
        scored.sort(key=lambda x: -x[0])
        out, per_file = [], {}
        floor = max(0.5, scored[0][0] * 0.72) if scored else 1
        for sc, s, m in scored:
            if sc < floor or per_file.get(m["file_id"], 0) >= 2:
                continue
            per_file[m["file_id"]] = per_file.get(m["file_id"], 0) + 1
            out.append({"text": s, "name": m["name"], "path": m["path"], "loc": m["loc"], "score": round(sc, 3)})
            if len(out) >= 5:
                break
        return out

    def _name_hits(self, flat_terms: list[str], kinds: set | None, since: float = 0) -> list[dict]:
        """파일 이름에 낱말이 들어간 파일(내용과 상관없이)."""
        if not flat_terms:
            return []
        where = " AND ".join("flat_name LIKE ?" for _ in flat_terms)
        args = [f"%{t}%" for t in flat_terms]
        if kinds:
            where += f" AND kind IN ({','.join('?' * len(kinds))})"
            args += sorted(kinds)
        if since:
            where += " AND mtime >= ?"
            args.append(since)
        rows = self.store.q(f"SELECT id, path, name, kind, mtime, size FROM files WHERE {where} ORDER BY mtime DESC LIMIT 20", args)
        return [dict(r) for r in rows]

    def _result(self, query, terms, files, summary, names, t0) -> dict:
        return {"query": query, "terms": terms, "files": files, "summary": summary, "names": names,
                "ms": int((time.time() - t0) * 1000)}


def snippet(text: str, terms: list[str], width: int = 170) -> str:
    """낱말이 처음 나오는 곳 주변 width 글자. 낱말이 없으면 앞부분."""
    text = re.sub(r"\s+", " ", text).strip()
    pos = -1
    for t in terms:
        pat = r"\s*".join(map(re.escape, t))
        m = re.search(pat, text, re.I)
        if m and (pos < 0 or m.start() < pos):
            pos = m.start()
    if pos < 0 or len(text) <= width:
        return text[:width] + ("…" if len(text) > width else "")
    start = max(0, pos - width // 3)
    end = min(len(text), start + width)
    return ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")
