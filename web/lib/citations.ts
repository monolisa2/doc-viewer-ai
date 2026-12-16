import type { Excerpt } from "./search";

export type Citation = {
  n: number;
  documentId: string;
  filename: string;
  fileType: string;
  page: number | null;
  locator: string | null;
  snippet: string;
};

/** 답에 쓰인 [n]·[1, 3] 을 발췌문의 문서 ID·쪽 번호로 바꾼다. 쓰인 번호만, 처음 나온 순서대로. */
export function extractCitations(answer: string, excerpts: Excerpt[]): Citation[] {
  const seen = new Set<number>();
  const out: Citation[] = [];
  const nums = [...answer.matchAll(/\[(\d{1,2}(?:\s*,\s*\d{1,2})*)\]/g)].flatMap((m) => m[1].split(",").map(Number));
  for (const n of nums) {
    const e = excerpts[n - 1];
    if (!e || seen.has(n)) continue;
    seen.add(n);
    out.push({
      n, documentId: e.documentId, filename: e.filename, fileType: e.fileType,
      page: e.page, locator: e.locator, snippet: e.content.slice(0, 200),
    });
  }
  return out;
}
