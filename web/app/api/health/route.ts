import { NextResponse } from "next/server";
import { sql } from "@/lib/db";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

// GET /api/health — web 이 DB에 연결되는지 확인(로그인 불필요, 내용 없음)
export async function GET() {
  try {
    const [r] = await sql`SELECT 1 AS ok, (SELECT count(*) FROM schema_migrations)::int AS migrations`;
    return NextResponse.json({ ok: true, db: r.ok === 1, migrations: r.migrations });
  } catch {
    return NextResponse.json({ ok: false, db: false }, { status: 503 });
  }
}
