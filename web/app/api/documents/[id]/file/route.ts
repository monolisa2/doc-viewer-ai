import { handle, HttpError, isUuid, notFound, requireUserId } from "@/lib/api";
import { sql } from "@/lib/db";
import { getStorage } from "@/lib/storage";

export const runtime = "nodejs";

const MIME: Record<string, string> = {
  pdf: "application/pdf",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  hwp: "application/x-hwp",
  hwpx: "application/hwp+zip",
};

// GET /api/documents/:id/file?variant=original|pdf[&download=1]
// 공개 URL 없이 항상 이 API를 거쳐 파일을 내려준다.
export const GET = handle(async (req: Request, { params }: { params: Promise<{ id: string }> }) => {
  const userId = await requireUserId();
  const { id } = await params;
  if (!isUuid(id)) throw notFound();
  const url = new URL(req.url);
  const variant = url.searchParams.get("variant") ?? "original";
  if (variant !== "original" && variant !== "pdf") throw new HttpError(400, "variant 는 original 또는 pdf 입니다.");

  const [doc] = await sql`
    SELECT filename, file_type, original_path, pdf_path FROM documents WHERE id = ${id} AND user_id = ${userId}`;
  if (!doc) throw notFound();

  let key: string = doc.original_path;
  let mime = MIME[doc.file_type] ?? "application/octet-stream";
  let name: string = doc.filename;
  if (variant === "pdf") {
    if (doc.file_type === "pdf") key = doc.original_path;
    else if (doc.pdf_path) key = doc.pdf_path;
    else throw new HttpError(404, "PDF 변환본이 없습니다.");
    mime = "application/pdf";
    name = name.replace(/\.[^.]+$/, "") + ".pdf";
  }
  const file = await getStorage().get(key);
  if (!file) throw notFound();

  const disposition = url.searchParams.get("download") === "1" ? "attachment" : "inline";
  return new Response(file.stream, {
    headers: {
      "Content-Type": mime,
      "Content-Length": String(file.size),
      "Content-Disposition": `${disposition}; filename*=UTF-8''${encodeURIComponent(name)}`,
      "Cache-Control": "private, no-store",
      // 올린 파일은 신뢰할 수 없다. 브라우저가 열더라도 스크립트·폼·같은 출처 권한 없이 열리게 한다.
      "Content-Security-Policy": "sandbox",
      "X-Content-Type-Options": "nosniff",
    },
  });
});
