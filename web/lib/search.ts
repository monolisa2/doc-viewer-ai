// 하이브리드 검색: 벡터(코사인) 상위 N + 트라이그램 키워드 상위 N → RRF(k=60) → 후보 20개를 cross-encoder 로 재정렬 → 상위 K.
// 재정렬을 끄거나(RERANK_PROVIDER=off) 실패하면 RRF 순서로 상위 K.
// 모든 쿼리에 user_id 조건을 건다(다른 사용자 문서가 섞이지 않게 하는 유일한 장치).
import { sql } from "./db";
import { env } from "./env";
import { embed, toPgVector } from "./embedding";
import { rerankScores } from "./rerank";

export type Excerpt = {
  chunkId: number;
  documentId: string;
  filename: string;
  fileType: string;
  page: number | null;
  locator: string | null;
  content: string;
  score: number;
  keywordScore: number;
  vectorDistance: number | null;
  rerankScore?: number;
};

export type SearchOptions = { rerank?: boolean; finalK?: number };

const RRF_K = 60;

// 한국어 조사·어미를 대충 떼어 키워드 후보를 만든다(형태소 분석기 없이).
const SUFFIXES = [
  "에서는", "으로는", "이었나요", "였나요", "인가요", "인지요", "입니까", "습니까", "할까요", "나요", "가요", "까요",
  "에서", "에게", "으로", "까지", "부터", "보다", "처럼", "이라", "이란", "인가", "인지", "이야", "이다", "니다",
  "은", "는", "이", "가", "을", "를", "에", "의", "와", "과", "로", "도", "만", "요", "야",
];
const STOP = new Set([
  "무엇", "뭐야", "뭔가", "어떻게", "어떤", "얼마", "얼마나", "언제", "어디", "누구", "알려줘", "알려", "주세요",
  "있나", "있어", "있는", "있습니까", "되나", "되는", "하는", "했나", "대해", "대한", "관련", "그럼", "그건", "그리고",
  "what", "how", "when", "where", "who", "the", "is", "are", "of", "and", "for",
]);

export function keywordTerms(q: string): string[] {
  const out = new Set<string>();
  for (let w of q.toLowerCase().split(/[^\p{L}\p{N},.\-]+/u)) {
    w = w.replace(/^[,.\-]+|[,.\-]+$/g, "");
    if (!w) continue;
    if (/^\p{Script=Hangul}+$/u.test(w)) {
      for (const s of SUFFIXES) {
        if (w.length - s.length >= 2 && w.endsWith(s)) { w = w.slice(0, -s.length); break; }
      }
    }
    if (w.length < 2 && !/\d/.test(w)) continue;
    if (STOP.has(w)) continue;
    out.add(w);
  }
  return [...out].slice(0, 12);
}

export async function hybridSearch(userId: string, question: string, documentIds?: string[], opts: SearchOptions = {}): Promise<Excerpt[]> {
  const topK = env.searchTopK;
  const finalK = opts.finalK ?? env.searchFinalK;
  const useRerank = (opts.rerank ?? true) && env.rerankProvider !== "off";
  const [qvec] = await embed([question], "query");
  const vec = toPgVector(qvec);
  const terms = keywordTerms(question);
  const docFilter = documentIds?.length ? sql`AND c.document_id = ANY(${documentIds}::uuid[])` : sql``;

  const { vectorIds, keywordRows } = await sql.begin(async (tx) => {
    await tx`SET LOCAL hnsw.iterative_scan = 'relaxed_order'`;
    await tx`SET LOCAL hnsw.ef_search = 200`;
    const vectorIds = await tx<{ id: number; dist: number }[]>`
      SELECT c.id::int AS id, (c.embedding <=> ${vec}::vector)::float8 AS dist
      FROM chunks c JOIN documents d ON d.id = c.document_id
      WHERE c.user_id = ${userId} AND d.user_id = ${userId} AND d.status = 'ready'
        AND c.embedding IS NOT NULL ${docFilter}
      ORDER BY c.embedding <=> ${vec}::vector
      LIMIT ${topK}`;
    let keywordRows: { id: number; score: number }[] = [];
    if (terms.length) {
      const patterns = terms.map((t) => `%${t.replace(/[\\%_]/g, (m) => "\\" + m)}%`);
      keywordRows = await tx<{ id: number; score: number }[]>`
        SELECT c.id::int AS id,
          (SELECT sum(word_similarity(t, c.content)) FROM unnest(${terms}::text[]) AS t)::float8
            + (SELECT count(*) FROM unnest(${patterns}::text[]) AS p WHERE c.content ILIKE p)::float8 AS score
        FROM chunks c JOIN documents d ON d.id = c.document_id
        WHERE c.user_id = ${userId} AND d.user_id = ${userId} AND d.status = 'ready'
          AND c.content ILIKE ANY(${patterns}::text[]) ${docFilter}
        ORDER BY score DESC
        LIMIT ${topK}`;
    }
    return { vectorIds, keywordRows };
  });

  const fused = new Map<number, { rrf: number; kw: number; dist: number | null }>();
  vectorIds.forEach((r, i) => fused.set(r.id, { rrf: 1 / (RRF_K + i + 1), kw: 0, dist: r.dist }));
  keywordRows.forEach((r, i) => {
    const cur = fused.get(r.id) ?? { rrf: 0, kw: 0, dist: null };
    cur.rrf += 1 / (RRF_K + i + 1);
    cur.kw = r.score;
    fused.set(r.id, cur);
  });
  const top = [...fused.entries()].sort((a, b) => b[1].rrf - a[1].rrf).slice(0, useRerank ? Math.max(finalK, env.rerankCandidates) : finalK);
  if (!top.length) return [];

  const ids = top.map(([id]) => id);
  const rows = await sql<{ id: number; documentId: string; filename: string; fileType: string; page: number | null; locator: string | null; content: string }[]>`
    SELECT c.id::int AS id, c.document_id AS "documentId", d.filename, d.file_type AS "fileType", c.page, c.locator, c.content
    FROM chunks c JOIN documents d ON d.id = c.document_id
    WHERE c.id = ANY(${ids}::bigint[]) AND c.user_id = ${userId} AND d.user_id = ${userId}`;
  const byId = new Map(rows.map((r) => [r.id, r]));
  let out: Excerpt[] = top
    .filter(([id]) => byId.has(id))
    .map(([id, s]) => {
      const r = byId.get(id)!;
      return { chunkId: id, ...r, score: s.rrf, keywordScore: s.kw, vectorDistance: s.dist };
    });
  if (useRerank) {
    const scores = await rerankScores(question, out.map((e) => e.content));
    if (scores) {
      // 점수가 같으면 원래(RRF) 순서를 지킨다
      out = out.map((e, i) => ({ ...e, rerankScore: scores[i], i })).sort((a, b) => b.rerankScore - a.rerankScore || a.i - b.i)
        .map(({ i: _i, ...e }) => e);
    }
  }
  return out.slice(0, finalK);
}
