import { NextResponse } from "next/server";
import { handle, isUuid, notFound, requireUserId } from "@/lib/api";
import { sql } from "@/lib/db";

export const runtime = "nodejs";

// GET /api/conversations/:id — 대화 한 건의 메시지와 출처
export const GET = handle(async (_req: Request, { params }: { params: Promise<{ id: string }> }) => {
  const userId = await requireUserId();
  const { id } = await params;
  if (!isUuid(id)) throw notFound();
  const [conv] = await sql`
    SELECT id, title, created_at AS "createdAt" FROM conversations WHERE id = ${id} AND user_id = ${userId}`;
  if (!conv) throw notFound();
  const messages = await sql`
    SELECT id::int AS id, role, content, citations, created_at AS "createdAt"
    FROM messages WHERE conversation_id = ${id} AND user_id = ${userId} ORDER BY id`;
  return NextResponse.json({ conversation: conv, messages });
});
