import { NextResponse } from "next/server";
import { handle, HttpError, isUuid, notFound, requireUserId } from "@/lib/api";
import { sql } from "@/lib/db";

export const runtime = "nodejs";

// POST /api/documents/:id/retry — failed 문서를 다시 처리 대기열에 넣는다("다시 시도" 버튼).
export const POST = handle(async (_req: Request, { params }: { params: Promise<{ id: string }> }) => {
  const userId = await requireUserId();
  const { id } = await params;
  if (!isUuid(id)) throw notFound();
  const [doc] = await sql`SELECT status FROM documents WHERE id = ${id} AND user_id = ${userId}`;
  if (!doc) throw notFound();
  if (doc.status !== "failed") throw new HttpError(409, "실패한 문서만 다시 시도할 수 있습니다.");
  await sql`
    UPDATE documents SET status = 'queued', error = NULL, attempts = 0
    WHERE id = ${id} AND user_id = ${userId} AND status = 'failed'`;
  return NextResponse.json({ id, status: "queued" }, { status: 202 });
});
