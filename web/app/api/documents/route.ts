import { NextResponse } from "next/server";
import { handle, HttpError, requireUserId } from "@/lib/api";
import { sql } from "@/lib/db";
import { env } from "@/lib/env";
import { sniffFile } from "@/lib/filetype";
import { getStorage, originalKey, docPrefix } from "@/lib/storage";
import { consume, refund } from "@/lib/usage";
import { DOC_COLUMNS, type DocRow } from "@/lib/documents";

export const runtime = "nodejs";

// GET /api/documents — 내 문서 목록, 최신순
export const GET = handle(async () => {
  const userId = await requireUserId();
  const rows = await sql<DocRow[]>`
    SELECT ${DOC_COLUMNS} FROM documents WHERE user_id = ${userId} ORDER BY created_at DESC`;
  return NextResponse.json({ documents: rows });
});

const tooLarge = () => new HttpError(413, `파일이 너무 큽니다. 파일당 ${env.maxUploadBytes / 1024 / 1024}MB까지 올릴 수 있습니다.`);

// POST /api/documents — multipart 업로드(필드명 file). 검증 후 저장하고 queued 로 등록, 202.
export const POST = handle(async (req: Request) => {
  const userId = await requireUserId();
  // 본문 크기를 모르면(청크 전송) 메모리에 끝없이 받게 되므로 거절하고, 크면 본문을 읽기 전에 거절한다.
  const lenHeader = req.headers.get("content-length");
  if (lenHeader == null) throw new HttpError(411, "파일 크기를 알 수 없는 업로드는 받을 수 없습니다.");
  const len = Number(lenHeader);
  if (!Number.isFinite(len) || len > env.maxUploadBytes + 1024 * 1024) throw tooLarge();

  let form: FormData;
  try {
    form = await req.formData();
  } catch {
    throw new HttpError(400, "업로드 형식이 올바르지 않습니다.");
  }
  const file = form.get("file");
  if (!(file instanceof File)) throw new HttpError(400, "file 필드가 필요합니다.");
  if (file.size === 0) throw new HttpError(400, "빈 파일입니다.");
  if (file.size > env.maxUploadBytes) throw tooLarge();

  const buf = Buffer.from(await file.arrayBuffer());
  const sniff = sniffFile(buf);
  if (!sniff.ok) throw new HttpError(415, sniff.reason);

  await consume(userId, "uploads");
  const id = crypto.randomUUID();
  const filename = (file.name || `document.${sniff.type}`).replace(/[\\/\u0000-\u001f]/g, "_").slice(0, 255);
  const key = originalKey(userId, id, sniff.type);
  try {
    await getStorage().put(key, buf);
    await sql`
      INSERT INTO documents (id, user_id, filename, file_type, size_bytes, status, original_path)
      VALUES (${id}, ${userId}, ${filename}, ${sniff.type}, ${buf.length}, 'queued', ${key})`;
  } catch (e) {
    await getStorage().deletePrefix(docPrefix(userId, id)).catch(() => {});
    await refund(userId, "uploads");
    throw e;
  }
  return NextResponse.json({ id, filename, fileType: sniff.type, status: "queued" }, { status: 202 });
});
