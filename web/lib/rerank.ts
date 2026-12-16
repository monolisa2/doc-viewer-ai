// 검색 재정렬(리랭킹). 하이브리드 검색(벡터+키워드 RRF) 후보를 cross-encoder 로 질문과 한 쌍씩 다시 채점한다.
// 모델은 Compose 안의 embed 서비스(로컬, 키 없음)가 돌린다. 실패하면 null 을 돌려 호출한 쪽이 RRF 순서를 그대로 쓴다.
import { env } from "./env";

export async function rerankScores(question: string, texts: string[]): Promise<number[] | null> {
  if (env.rerankProvider === "off" || texts.length < 2) return null;
  try {
    const res = await fetch(`${env.rerankUrl.replace(/\/$/, "")}/rerank`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query: question, texts }),
      signal: AbortSignal.timeout(env.rerankTimeoutMs),
    });
    if (!res.ok) throw new Error(`rerank ${res.status}`);
    const { scores } = (await res.json()) as { scores: number[] };
    if (!Array.isArray(scores) || scores.length !== texts.length) throw new Error("rerank: 점수 개수가 맞지 않음");
    return scores;
  } catch (e) {
    console.warn("[search] 재정렬 실패, 하이브리드 순서를 씁니다:", e instanceof Error ? e.message : e);
    return null;
  }
}
