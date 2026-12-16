// 환경 변수는 이 파일에서만 읽는다. 값이 없으면 기본값을 쓴다.
const num = (v: string | undefined, d: number) => {
  const n = Number(v);
  return Number.isFinite(n) && n > 0 ? n : d;
};

export const env = {
  databaseUrl: process.env.DATABASE_URL ?? "",
  fileStorageDir: process.env.FILE_STORAGE_DIR ?? "/data/files",
  maxUploadBytes: num(process.env.MAX_UPLOAD_MB, 50) * 1024 * 1024,
  dailyQuestionLimit: num(process.env.DAILY_QUESTION_LIMIT, 30),
  dailyUploadLimit: num(process.env.DAILY_UPLOAD_LIMIT, 20),
  usageTimezone: process.env.USAGE_TIMEZONE ?? "Asia/Seoul",
  // LLM
  llmProvider: (process.env.LLM_PROVIDER ?? "anthropic") as "anthropic" | "mock",
  llmModel: process.env.LLM_MODEL || "claude-opus-5-5",
  llmEffort: (process.env.LLM_EFFORT || "medium") as "low" | "medium" | "high",
  llmFallbacks: process.env.LLM_FALLBACKS ?? "default",
  // 임베딩
  embeddingProvider: (process.env.EMBEDDING_PROVIDER ?? "local") as "local" | "openai_compatible",
  embeddingUrl: process.env.EMBEDDING_URL ?? "http://embed:8001",
  embeddingModel: process.env.EMBEDDING_MODEL ?? "",
  embeddingApiKey: process.env.EMBEDDING_API_KEY ?? "",
  embeddingDim: num(process.env.EMBEDDING_DIM, 384),
  // 검색
  searchTopK: num(process.env.SEARCH_TOP_K, 20),
  searchFinalK: num(process.env.SEARCH_FINAL_K, 8),
  // 개발용 로그인(운영에서는 절대 켜지 않는다)
  devLogin: process.env.AUTH_DEV_LOGIN === "1",
};
