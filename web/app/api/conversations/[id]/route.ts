import { NextResponse } from "next/server";
import { HttpError, handle, isUuid, notFound, requireUserId } from "@/lib/api";
import { sql } from "@/lib/db";

export const runtime = "nodejs";
type Ctx = { params: Promise<{ id: string }> };

// GET /api/conversations/:id — 대화 한 건의 메시지와 출처
export const GET = handle(async (_req: Request, { params }: Ctx) => {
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

// PATCH /api/conversations/:id  { title } — 대화 이름 바꾸기
export const PATCH = handle(async (req: Request, { params }: Ctx) => {
  const userId = await requireUserId();
  const { id } = await params;
  if (!isUuid(id)) throw notFound();
  const body = await req.json().catch(() => null);
  const title = typeof body?.title === "string" ? body.title.replace(/\s+/g, " ").trim() : "";
  if (!title) throw new HttpError(400, "대화 이름을 입력하세요.");
  if (title.length > 100) throw new HttpError(400, "대화 이름은 100자까지 쓸 수 있습니다.");
  const [conv] = await sql`
    UPDATE conversations SET title = ${title} WHERE id = ${id} AND user_id = ${userId}
    RETURNING id, title, created_at AS "createdAt"`;
  if (!conv) throw notFound();
  return NextResponse.json({ conversation: conv });
});

// DELETE /api/conversations/:id — 대화와 그 메시지(CASCADE)를 지운다.
export const DELETE = handle(async (_req: Request, { params }: Ctx) => {
  const userId = await requireUserId();
  const { id } = await params;
  if (!isUuid(id)) throw notFound();
  const rows = await sql`DELETE FROM conversations WHERE id = ${id} AND user_id = ${userId} RETURNING id`;
  if (!rows.length) throw notFound();
  return new NextResponse(null, { status: 204 });
});
