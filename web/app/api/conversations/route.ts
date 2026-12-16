import { NextResponse } from "next/server";
import { handle, requireUserId } from "@/lib/api";
import { sql } from "@/lib/db";

export const runtime = "nodejs";

// GET /api/conversations — 내 대화 목록
export const GET = handle(async () => {
  const userId = await requireUserId();
  const rows = await sql`
    SELECT id, title, created_at AS "createdAt" FROM conversations
    WHERE user_id = ${userId} ORDER BY created_at DESC LIMIT 100`;
  return NextResponse.json({ conversations: rows });
});
