// Google Gemini API(generativelanguage.googleapis.com) 호출. SDK 없이 fetch 만 쓴다.
// 키는 GEMINI_API_KEY 환경 변수에서 읽어 x-goog-api-key 헤더로만 보낸다(URL·로그에 남기지 않는다).
// 무료 등급의 분당 한도(429)·일시 과부하(503)는 첫 토큰을 받기 전까지만 기다렸다가 다시 보낸다.
import { env } from "./env";

export type GeminiTurn = { role: "user" | "model"; text: string };

type Options = {
  system: string;
  turns: GeminiTurn[];
  maxTokens: number;
  effort: "minimal" | "low" | "medium" | "high";
};

/** 안전 필터 등으로 답을 내지 않은 경우. */
export class GeminiRefusal extends Error {}

const BLOCKED = new Set(["SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION", "IMAGE_SAFETY"]);
const RETRYABLE = new Set([429, 500, 502, 503, 504]);

function body({ system, turns, maxTokens, effort }: Options) {
  // Gemini 2.x 는 thinkingBudget(토큰 수), 3.x 부터는 thinkingLevel 을 쓴다.
  const thinkingConfig = /^gemini-2\./.test(env.llmModel)
    ? { thinkingBudget: { minimal: 0, low: 1024, medium: 4096, high: 8192 }[effort] }
    : { thinkingLevel: effort };
  return JSON.stringify({
    systemInstruction: { parts: [{ text: system }] },
    contents: turns.map((t) => ({ role: t.role, parts: [{ text: t.text }] })),
    generationConfig: { maxOutputTokens: maxTokens, thinkingConfig },
  });
}

/** 429 응답의 RetryInfo.retryDelay("37s")를 밀리초로. 없으면 null. */
function retryDelayMs(errBody: string): number | null {
  const m = /"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"/.exec(errBody);
  return m ? Math.ceil(Number(m[1]) * 1000) : null;
}

/** 하루 한도(…PerDay…) 초과는 기다려도 몇 시간 안에 풀리지 않으므로 다시 보내지 않는다. */
const isDailyQuota = (status: number, errBody: string) => status === 429 && /PerDay/i.test(errBody);

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

async function post(method: "generateContent" | "streamGenerateContent", opts: Options): Promise<Response> {
  const key = process.env.GEMINI_API_KEY;
  if (!key) throw new Error("GEMINI_API_KEY 가 설정되지 않았습니다.");
  const url = `${env.geminiBaseUrl}/models/${encodeURIComponent(env.llmModel)}:${method}${method === "streamGenerateContent" ? "?alt=sse" : ""}`;
  const payload = body(opts);
  for (let attempt = 0; ; attempt++) {
    let res: Response | null = null;
    let detail = "";
    try {
      res = await fetch(url, {
        method: "POST",
        headers: { "content-type": "application/json", "x-goog-api-key": key },
        body: payload,
        signal: AbortSignal.timeout(env.llmTimeoutMs),
      });
      if (res.ok) return res;
      detail = await res.text().catch(() => "");
    } catch (e) {
      detail = e instanceof Error ? e.name : "network";
    }
    const status = res?.status ?? 0;
    if (isDailyQuota(status, detail)) {
      throw new Error(`Gemini 무료 등급 하루 요청 한도 초과(모델 ${env.llmModel}). 내일 다시 하거나 LLM_MODEL 을 다른 모델로 바꾸세요.`);
    }
    if ((status && !RETRYABLE.has(status)) || attempt >= env.llmMaxRetries) {
      // 응답 본문에는 키가 들어 있지 않다. 상태와 앞부분만 남긴다.
      throw new Error(`Gemini ${method} 실패: ${status || detail} ${status ? detail.slice(0, 300) : ""}`.trim());
    }
    const wait = Math.min(60_000, retryDelayMs(detail) ?? 2000 * 2 ** attempt) + Math.floor(Math.random() * 500);
    console.warn(`[gemini] ${status || detail}, ${Math.round(wait / 1000)}초 뒤 다시 시도 (${attempt + 1}/${env.llmMaxRetries})`);
    await sleep(wait);
  }
}

type Chunk = {
  candidates?: { content?: { parts?: { text?: string; thought?: boolean }[] }; finishReason?: string }[];
  promptFeedback?: { blockReason?: string };
};

function texts(c: Chunk): string {
  if (c.promptFeedback?.blockReason) throw new GeminiRefusal(c.promptFeedback.blockReason);
  const cand = c.candidates?.[0];
  if (cand?.finishReason && BLOCKED.has(cand.finishReason)) throw new GeminiRefusal(cand.finishReason);
  return (cand?.content?.parts ?? []).filter((p) => !p.thought && p.text).map((p) => p.text).join("");
}

/** 한 번에 받는 호출(후속 질문 재작성 등). */
export async function geminiGenerate(opts: Options): Promise<string> {
  const res = await post("generateContent", opts);
  return texts((await res.json()) as Chunk);
}

/** SSE 스트리밍 호출. 텍스트 조각을 흘려보낸다. */
export async function* geminiStream(opts: Options): AsyncGenerator<string> {
  const res = await post("streamGenerateContent", opts);
  if (!res.body) throw new Error("Gemini 스트림 본문이 없습니다.");
  const decoder = new TextDecoder();
  let buf = "";
  for await (const bytes of res.body as unknown as AsyncIterable<Uint8Array>) {
    buf += decoder.decode(bytes, { stream: true });
    let i: number;
    while ((i = buf.search(/\r?\n\r?\n/)) >= 0) {
      const raw = buf.slice(0, i);
      buf = buf.slice(i).replace(/^\r?\n\r?\n/, "");
      const data = raw.split(/\r?\n/).filter((l) => l.startsWith("data:")).map((l) => l.slice(5).trimStart()).join("");
      if (!data) continue;
      const t = texts(JSON.parse(data) as Chunk);
      if (t) yield t;
    }
  }
  const rest = buf.split(/\r?\n/).filter((l) => l.startsWith("data:")).map((l) => l.slice(5).trimStart()).join("");
  if (rest) {
    const t = texts(JSON.parse(rest) as Chunk);
    if (t) yield t;
  }
}
