import { NextResponse } from "next/server";
import { handle, isUuid, notFound, requireUserId } from "@/lib/api";
import { sql } from "@/lib/db";
import { convPrefix, getStorage } from "@/lib/storage";
import { CONV_COLUMNS } from "@/lib/conversions";

export const runtime = "nodejs";
type Ctx = { params: Promise<{ id: string }> };

// GET /api/conversions/:id — 변환 상태
export const GET = handle(async (_req: Request, { params }: Ctx) => {
  const userId = await requireUserId();
  const { id } = await params;
  if (!isUuid(id)) throw notFound();
  const [row] = await sql`SELECT ${CONV_COLUMNS} FROM conversions WHERE id = ${id} AND user_id = ${userId}`;
  if (!row) throw notFound();
  return NextResponse.json({ conversion: row });
});

// DELETE /api/conversions/:id — 기록과 파일을 지운다.
export const DELETE = handle(async (_req: Request, { params }: Ctx) => {
  const userId = await requireUserId();
  const { id } = await params;
  if (!isUuid(id)) throw notFound();
  const rows = await sql`DELETE FROM conversions WHERE id = ${id} AND user_id = ${userId} RETURNING id`;
  if (!rows.length) throw notFound();
  await getStorage().deletePrefix(convPrefix(userId, id));
  return new NextResponse(null, { status: 204 });
});
