"use client";
// PDF·한글 뷰어가 함께 쓰는 조각: 문서 안 찾기 상자, 찾은 곳 강조, 썸네일 지연 그리기.
import { useEffect, useRef, useState } from "react";

/** 찾은 한 곳. 좌표는 쪽 크기에 대한 비율(0~1)이라 확대·축소와 상관없이 맞는다. */
export type FindMatch = { page: number; rects: { x: number; y: number; w: number; h: number }[] };

/** 공백을 빼고 소문자로 맞춘 글자열과, 각 글자가 원래 어느 조각(item)의 몇 번째 글자인지. */
export function normalizeForFind(items: string[]) {
  const chars: string[] = [];
  const pos: [number, number][] = [];
  items.forEach((s, i) => {
    for (let j = 0; j < s.length; j++) {
      if (/\s/.test(s[j])) continue;
      chars.push(s[j].toLowerCase());
      pos.push([i, j]);
    }
  });
  return { text: chars.join(""), pos };
}
export const normalizeQuery = (q: string) => q.replace(/\s+/g, "").toLowerCase();

export function FindBox({
  onSearch, count, index, busy, onMove, onClear,
}: {
  onSearch: (q: string) => void; count: number | null; index: number; busy: boolean;
  onMove: (delta: number) => void; onClear: () => void;
}) {
  const [q, setQ] = useState("");
  return (
    <div className="findbox" role="search">
      <input
        type="search" value={q} placeholder="문서 안에서 찾기" aria-label="문서 안에서 찾기" data-testid="find-input"
        onChange={(e) => { setQ(e.target.value); if (!e.target.value) onClear(); }}
        onKeyDown={(e) => {
          if (e.key !== "Enter" || e.nativeEvent.isComposing) return;
          e.preventDefault();
          // 같은 검색어로 다시 Enter 를 누르면 다음 결과로 간다.
          if (count !== null && count > 0 && e.currentTarget.dataset.last === q) onMove(e.shiftKey ? -1 : 1);
          else { e.currentTarget.dataset.last = q; onSearch(q); }
        }}
      />
      <span className="muted find-count" data-testid="find-count">
        {busy ? "찾는 중…" : count === null ? "" : count === 0 ? "없음" : `${index + 1}/${count}`}
      </span>
      <button className="icon-btn" aria-label="이전 결과" disabled={!count} onClick={() => onMove(-1)}>▲</button>
      <button className="icon-btn" aria-label="다음 결과" disabled={!count} onClick={() => onMove(1)}>▼</button>
    </div>
  );
}

/** 쪽 위에 겹쳐 찾은 곳을 칠한다. current 는 지금 고른 결과(더 진하게). */
export function HighlightLayer({ matches, current }: { matches: FindMatch[]; current: FindMatch | null }) {
  return (
    <div className="hl-layer" aria-hidden>
      {matches.flatMap((m, i) =>
        m.rects.map((r, j) => (
          <div
            key={`${i}-${j}`} className={`hl${m === current ? " current" : ""}`} data-testid="find-hl"
            style={{ left: `${r.x * 100}%`, top: `${r.y * 100}%`, width: `${r.w * 100}%`, height: `${r.h * 100}%` }}
          />
        )),
      )}
    </div>
  );
}

/** 화면에 보일 때 한 번만 true 가 된다(썸네일을 필요할 때만 그리려고). */
export function useVisibleOnce<T extends Element>() {
  const ref = useRef<T>(null);
  const [visible, setVisible] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el || visible) return;
    const io = new IntersectionObserver((es) => {
      if (es.some((e) => e.isIntersecting)) { setVisible(true); io.disconnect(); }
    }, { rootMargin: "200px" });
    io.observe(el);
    return () => io.disconnect();
  }, [visible]);
  return [ref, visible] as const;
}

/** 지금 쪽의 썸네일이 목록에서 보이도록 스크롤한다. */
export function useScrollActiveThumb(page: number) {
  const listRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    listRef.current?.querySelector<HTMLElement>(`[data-thumb="${page}"]`)?.scrollIntoView({ block: "nearest" });
  }, [page]);
  return listRef;
}

/** 입력칸이 아닌 곳에서 ←/→ 로 쪽을 넘긴다. */
export function usePageKeys(prev: () => void, next: () => void) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t.closest("input, textarea, select, [contenteditable]")) return;
      if (e.key === "ArrowLeft" || e.key === "PageUp") prev();
      else if (e.key === "ArrowRight" || e.key === "PageDown") next();
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  });
}
