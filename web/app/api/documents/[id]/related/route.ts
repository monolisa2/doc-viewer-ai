import { NextResponse } from "next/server";
import { handle, isUuid, notFound, requireUserId } from "@/lib/api";
import { getOwnDocument } from "@/lib/documents";
import { relatedDocuments } from "@/lib/related";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
type Ctx = { params: Promise<{ id: string }> };

// GET /api/documents/:id/related — 이 문서와 내용이 비슷한 내 문서(최대 5개, 유사도 순)
export const GET = handle(async (_req: Request, { params }: Ctx) => {
  const userId = await requireUserId();
  const { id } = await params;
  if (!isUuid(id)) throw notFound();
  await getOwnDocument(userId, id); // 남의 문서면 404
  const related = await relatedDocuments(userId, id);
  return NextResponse.json({
    related: related.map((r) => ({ ...r, summary: r.summary?.split("\n")[0] ?? null, similarity: Math.round(r.similarity * 1000) / 1000 })),
  });
});
