// 환경 변수는 이 파일에서만 읽는다. 값이 없으면 기본값을 쓴다.
const num = (v: string | undefined, d: number) => {
  const n = Number(v);
  return Number.isFinite(n) && n > 0 ? n : d;
};

export type LlmProvider = "anthropic" | "gemini" | "mock";
export const DEFAULT_MODELS: Record<LlmProvider, string> = {
  anthropic: "claude-opus-5-5",
  gemini: "gemini-3.5-flash-lite", // 무료 등급 하루 한도가 넉넉한 쪽(gemini-3.5-flash 는 하루 20회)
  mock: "mock",
};

function llmProvider(): LlmProvider {
  const p = (process.env.LLM_PROVIDER || "anthropic").toLowerCase();
  return p === "gemini" || p === "mock" ? p : "anthropic";
}

/** LLM_MODEL 이 비었거나 다른 공급자의 모델(예: gemini 인데 claude-…)이면 공급자 기본 모델을 쓴다.
 * 그래서 LLM_PROVIDER 한 줄만 바꿔도 전환된다. */
function llmModel(): string {
  const provider = llmProvider();
  const m = (process.env.LLM_MODEL || "").trim();
  if (!m) return DEFAULT_MODELS[provider];
  if (provider === "gemini" && !m.startsWith("gemini")) return DEFAULT_MODELS.gemini;
  if (provider === "anthropic" && m.startsWith("gemini")) return DEFAULT_MODELS.anthropic;
  return m;
}

export const env = {
  databaseUrl: process.env.DATABASE_URL ?? "",
  fileStorageDir: process.env.FILE_STORAGE_DIR ?? "/data/files",
  maxUploadBytes: num(process.env.MAX_UPLOAD_MB, 50) * 1024 * 1024,
  dailyQuestionLimit: num(process.env.DAILY_QUESTION_LIMIT, 30),
  dailyUploadLimit: num(process.env.DAILY_UPLOAD_LIMIT, 20),
  dailyConversionLimit: num(process.env.DAILY_CONVERSION_LIMIT, 30),
  dailyGuestConversionLimit: num(process.env.DAILY_GUEST_CONVERSION_LIMIT, 20),
  usageTimezone: process.env.USAGE_TIMEZONE ?? "Asia/Seoul",
  // LLM: LLM_PROVIDER 한 줄로 anthropic(Claude) / gemini(Google, 무료 등급 가능) / mock 을 바꾼다.
  llmProvider: llmProvider(),
  llmModel: llmModel(),
  // 화면 안내(시작·개인정보 화면)에 쓰는 공급자 이름
  llmProviderLabel: { anthropic: "Anthropic Claude", gemini: "Google Gemini", mock: "외부 전송 없음(시험용)" }[llmProvider()],
  llmEffort: (process.env.LLM_EFFORT || "medium") as "low" | "medium" | "high",
  llmFallbacks: process.env.LLM_FALLBACKS ?? "default",
  llmMaxRetries: num(process.env.LLM_MAX_RETRIES, 5), // gemini: 429·503 에 다시 보낼 횟수
  llmTimeoutMs: num(process.env.LLM_TIMEOUT_SEC, 120) * 1000,
  geminiBaseUrl: (process.env.GEMINI_BASE_URL || "https://generativelanguage.googleapis.com/v1beta").replace(/\/$/, ""),
  // 임베딩
  embeddingProvider: (process.env.EMBEDDING_PROVIDER ?? "local") as "local" | "openai_compatible",
  embeddingUrl: process.env.EMBEDDING_URL ?? "http://embed:8001",
  embeddingModel: process.env.EMBEDDING_MODEL ?? "",
  embeddingApiKey: process.env.EMBEDDING_API_KEY ?? "",
  embeddingDim: num(process.env.EMBEDDING_DIM, 384),
  // 검색
  searchTopK: num(process.env.SEARCH_TOP_K, 20),
  searchFinalK: num(process.env.SEARCH_FINAL_K, 8),
  // 검색 재정렬(리랭킹): local = embed 서비스의 /rerank(cross-encoder), off = 하이브리드(RRF) 순서 그대로
  rerankProvider: (process.env.RERANK_PROVIDER === "off" ? "off" : "local") as "local" | "off",
  // 기본은 로컬 embed 서비스(임베딩을 외부 API로 바꿔도 리랭커는 embed 서비스에서 돈다)
  rerankUrl: process.env.RERANK_URL || ((process.env.EMBEDDING_PROVIDER ?? "local") === "local" && process.env.EMBEDDING_URL) || "http://embed:8001",
  rerankCandidates: num(process.env.RERANK_CANDIDATES, 20),
  rerankTimeoutMs: num(process.env.RERANK_TIMEOUT_SEC, 20) * 1000,
  // 개발용 로그인(운영에서는 절대 켜지 않는다)
  devLogin: process.env.AUTH_DEV_LOGIN === "1",
};
