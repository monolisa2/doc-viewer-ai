import postgres from "postgres";
import { drizzle } from "drizzle-orm/postgres-js";
import { env } from "./env";
import * as schema from "./schema";

// 개발 서버의 핫 리로드에서 연결이 늘어나지 않도록 전역에 하나만 둔다.
const g = globalThis as unknown as { __sql?: postgres.Sql };
export const sql = g.__sql ?? postgres(env.databaseUrl, { max: 10, onnotice: () => {} });
if (process.env.NODE_ENV !== "production") g.__sql = sql;

export const db = drizzle(sql, { schema });
