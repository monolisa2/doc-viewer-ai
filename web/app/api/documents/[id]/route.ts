import { NextResponse } from "next/server";
import { handle, isUuid, notFound, requireUserId } from "@/lib/api";
import { sql } from "@/lib/db";
import { getOwnDocument } from "@/lib/documents";
import { getStorage, docPrefix } from "@/lib/storage";

export const runtime = "nodejs";
type Ctx = { params: Promise<{ id: string }> };

// GET /api/documents/:id — 상세와 처리 상태
export const GET = handle(async (_req: Request, { params }: Ctx) => {
  const userId = await requireUserId();
  const { id } = await params;
  if (!isUuid(id)) throw notFound();
  return NextResponse.json({ document: await getOwnDocument(userId, id) });
});

// DELETE /api/documents/:id — DB 행, 조각(CASCADE), 원본·변환 파일, 대화 출처의 문서 정보까지 지운다.
export const DELETE = handle(async (_req: Request, { params }: Ctx) => {
  const userId = await requireUserId();
  const { id } = await params;
  if (!isUuid(id)) throw notFound();
  await sql.begin(async (tx) => {
    const rows = await tx`DELETE FROM documents WHERE id = ${id} AND user_id = ${userId} RETURNING id`;
    if (rows.length === 0) throw notFound();
    // 대화 기록의 출처에서 지운 문서의 이름·발췌를 없애고 '삭제된 문서'로 표시한다.
    await tx`
      UPDATE messages SET citations = (
        SELECT COALESCE(jsonb_agg(
          CASE WHEN c->>'documentId' = ${id}
               THEN jsonb_build_object('n', c->'n', 'deleted', true)
               ELSE c END ORDER BY ord), '[]'::jsonb)
        FROM jsonb_array_elements(citations) WITH ORDINALITY AS t(c, ord))
      WHERE user_id = ${userId} AND citations @> ${JSON.stringify([{ documentId: id }])}::jsonb`;
  });
  await getStorage().deletePrefix(docPrefix(userId, id));
  return new NextResponse(null, { status: 204 });
});
