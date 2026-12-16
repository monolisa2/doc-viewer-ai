// 임베딩 인터페이스. EMBEDDING_PROVIDER 로 구현을 고른다.
//  - local: 같은 Compose 안의 embed 서비스(키 없이 도는 로컬 다국어 모델)
//  - openai_compatible: POST {EMBEDDING_URL}/embeddings 형식을 따르는 외부 임베딩 API(키 필요)
// 워커(worker/app/embeddings.py)와 같은 규칙을 쓴다. 둘이 다르면 검색이 맞지 않는다.
import { env } from "./env";

export type EmbedKind = "query" | "passage";

async function withRetry<T>(fn: () => Promise<T>, tries = 3): Promise<T> {
  let last: unknown;
  for (let i = 0; i <= tries; i++) {
    try {
      return await fn();
    } catch (e) {
      last = e;
      if (i < tries) await new Promise((r) => setTimeout(r, 500 * 2 ** i));
    }
  }
  throw last;
}

export async function embed(texts: string[], kind: EmbedKind): Promise<number[][]> {
  return withRetry(async () => {
    let res: Response;
    if (env.embeddingProvider === "openai_compatible") {
      res = await fetch(`${env.embeddingUrl.replace(/\/$/, "")}/embeddings`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${env.embeddingApiKey}` },
        body: JSON.stringify({ model: env.embeddingModel, input: texts }),
        signal: AbortSignal.timeout(30_000),
      });
    } else {
      res = await fetch(`${env.embeddingUrl.replace(/\/$/, "")}/embed`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ texts, kind }),
        signal: AbortSignal.timeout(30_000),
      });
    }
    if (!res.ok) throw new Error(`embedding API ${res.status}`);
    const body = await res.json();
    const vecs: number[][] =
      env.embeddingProvider === "openai_compatible"
        ? (body.data as { embedding: number[]; index: number }[]).sort((a, b) => a.index - b.index).map((d) => d.embedding)
        : body.embeddings;
    if (vecs.length !== texts.length || vecs.some((v) => v.length !== env.embeddingDim)) {
      throw new Error(`embedding dimension mismatch (expected ${env.embeddingDim})`);
    }
    return vecs;
  });
}

export const toPgVector = (v: number[]) => `[${v.join(",")}]`;
