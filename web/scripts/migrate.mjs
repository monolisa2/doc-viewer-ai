// db/migrations/*.sql 을 이름순으로 한 번씩 적용한다.
// {{EMBEDDING_DIM}} 은 환경 변수 EMBEDDING_DIM 으로 치환한다.
import fs from "node:fs";
import path from "node:path";
import postgres from "postgres";

const dir = process.env.MIGRATIONS_DIR || path.resolve(import.meta.dirname, "../../db/migrations");
const dim = Number(process.env.EMBEDDING_DIM);
if (!Number.isInteger(dim) || dim <= 0) {
  console.error("EMBEDDING_DIM 이 설정되지 않았습니다.");
  process.exit(1);
}
const sql = postgres(process.env.DATABASE_URL, { max: 1, onnotice: () => {} });

try {
  await sql`SELECT pg_advisory_lock(727274)`;
  await sql`CREATE TABLE IF NOT EXISTS schema_migrations (name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())`;
  const done = new Set((await sql`SELECT name FROM schema_migrations`).map((r) => r.name));
  const files = fs.readdirSync(dir).filter((f) => f.endsWith(".sql")).sort();
  for (const f of files) {
    if (done.has(f)) continue;
    const body = fs.readFileSync(path.join(dir, f), "utf8").replaceAll("{{EMBEDDING_DIM}}", String(dim));
    await sql.begin(async (tx) => {
      await tx.unsafe(body);
      await tx`INSERT INTO schema_migrations (name) VALUES (${f})`;
    });
    console.log(`migration applied: ${f}`);
  }
  // 이미 만들어진 DB의 벡터 차원이 설정과 다르면 바로 알린다.
  const [col] = await sql`
    SELECT format_type(atttypid, atttypmod) AS t FROM pg_attribute
    WHERE attrelid = 'chunks'::regclass AND attname = 'embedding'`;
  if (col && col.t !== `vector(${dim})`) {
    console.error(`chunks.embedding 이 ${col.t} 인데 EMBEDDING_DIM=${dim} 입니다. 임베딩 모델을 바꿨다면 README의 '임베딩 모델 바꾸기'를 따르세요.`);
    process.exit(1);
  }
  console.log("migrations up to date");
} finally {
  await sql.end();
}
