import { handle, HttpError, isUuid, notFound } from "@/lib/api";
import { getOwner, ownerCond } from "@/lib/owner";
import { sql } from "@/lib/db";
import { getStorage } from "@/lib/storage";
import { MIME, resultFilename, type TargetType } from "@/lib/convert";

export const runtime = "nodejs";

// GET /api/conversions/:id/file — 변환 결과를 내려받는다(항상 첨부 파일로).
export const GET = handle(async (_req: Request, { params }: { params: Promise<{ id: string }> }) => {
  const owner = await getOwner(false);
  const { id } = await params;
  if (!owner || !isUuid(id)) throw notFound();
  const [c] = await sql`
    SELECT filename, target_type, status, result_path FROM conversions WHERE id = ${id} AND ${ownerCond(owner)}`;
  if (!c) throw notFound();
  if (c.status !== "ready" || !c.result_path) throw new HttpError(409, "아직 변환이 끝나지 않았습니다.");
  const file = await getStorage().get(c.result_path);
  if (!file) throw notFound();
  const name = resultFilename(c.filename, c.target_type);
  return new Response(file.stream, {
    headers: {
      "Content-Type": MIME[c.target_type as TargetType] ?? "application/octet-stream",
      "Content-Length": String(file.size),
      "Content-Disposition": `attachment; filename="converted.${c.target_type}"; filename*=UTF-8''${encodeURIComponent(name)}`,
      "Cache-Control": "private, no-store",
      "Content-Security-Policy": "sandbox",
      "X-Content-Type-Options": "nosniff",
    },
  });
});
