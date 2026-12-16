// 사용자별 하루 한도. 날짜는 USAGE_TIMEZONE(기본 Asia/Seoul) 기준이다.
import { sql } from "./db";
import { env } from "./env";
import { HttpError } from "./api";

type Kind = "questions" | "uploads" | "conversions";
const LIMIT: Record<Kind, number> = {
  questions: env.dailyQuestionLimit, uploads: env.dailyUploadLimit, conversions: env.dailyConversionLimit,
};
const limitOf = (k: Kind) => LIMIT[k];
const LIMIT_MSG: Record<Kind, string> = {
  questions: `오늘 질문 한도(${env.dailyQuestionLimit}회)를 모두 썼습니다. 내일 다시 이용할 수 있습니다.`,
  uploads: `오늘 업로드 한도(${env.dailyUploadLimit}건)를 모두 썼습니다. 내일 다시 이용할 수 있습니다.`,
  conversions: `오늘 변환 한도(${env.dailyConversionLimit}건)를 모두 썼습니다. 내일 다시 이용할 수 있습니다.`,
};

/** 한도 안이면 1 늘리고, 넘으면 429. 동시에 들어와도 한도를 넘지 않도록 한 문장으로 처리한다. */
export async function consume(userId: string, kind: Kind) {
  const limit = limitOf(kind);
  const tz = env.usageTimezone;
  const col = sql(kind);
  const rows = await sql`
    INSERT INTO usage_daily (user_id, date, questions, uploads, conversions)
    VALUES (${userId}, (now() AT TIME ZONE ${tz})::date,
            ${kind === "questions" ? 1 : 0}, ${kind === "uploads" ? 1 : 0}, ${kind === "conversions" ? 1 : 0})
    ON CONFLICT (user_id, date) DO UPDATE SET ${col} = usage_daily.${col} + 1
    WHERE usage_daily.${col} < ${limit}
    RETURNING ${col} AS used`;
  if (rows.length === 0) throw new HttpError(429, LIMIT_MSG[kind]);
}

/** 처리에 실패한 요청은 사용량을 돌려준다. */
export async function refund(userId: string, kind: Kind) {
  const col = sql(kind);
  await sql`
    UPDATE usage_daily SET ${col} = GREATEST(${col} - 1, 0)
    WHERE user_id = ${userId} AND date = (now() AT TIME ZONE ${env.usageTimezone})::date`;
}

export async function remaining(userId: string) {
  const [row] = await sql`
    SELECT questions, uploads, conversions FROM usage_daily
    WHERE user_id = ${userId} AND date = (now() AT TIME ZONE ${env.usageTimezone})::date`;
  const q = row?.questions ?? 0;
  const u = row?.uploads ?? 0;
  const c = row?.conversions ?? 0;
  return {
    questions: { used: q, limit: env.dailyQuestionLimit, remaining: Math.max(env.dailyQuestionLimit - q, 0) },
    uploads: { used: u, limit: env.dailyUploadLimit, remaining: Math.max(env.dailyUploadLimit - u, 0) },
    conversions: { used: c, limit: env.dailyConversionLimit, remaining: Math.max(env.dailyConversionLimit - c, 0) },
  };
}
