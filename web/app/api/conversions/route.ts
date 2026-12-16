import { NextResponse } from "next/server";
import { handle, HttpError, requireUserId } from "@/lib/api";
import { sql } from "@/lib/db";
import { env } from "@/lib/env";
import { sniffFile } from "@/lib/filetype";
import { canConvert, ROUTES, TYPE_LABEL } from "@/lib/convert";
import { convPrefix, getStorage } from "@/lib/storage";
import { consume, refund } from "@/lib/usage";
import { CONV_COLUMNS } from "@/lib/conversions";

export const runtime = "nodejs";

// GET /api/conversions — 내 변환 목록(최근 24시간, 최신순)
export const GET = handle(async () => {
  const userId = await requireUserId();
  const rows = await sql`
    SELECT ${CONV_COLUMNS} FROM conversions WHERE user_id = ${userId} ORDER BY created_at DESC LIMIT 100`;
  return NextResponse.json({ conversions: rows });
});

const tooLarge = () => new HttpError(413, `파일이 너무 큽니다. 파일당 ${env.maxUploadBytes / 1024 / 1024}MB까지 변환할 수 있습니다.`);

// POST /api/conversions — multipart(file, target). 형식을 확인하고 변환 작업으로 등록한다. 202.
export const POST = handle(async (req: Request) => {
  const userId = await requireUserId();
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
  const target = String(form.get("target") ?? "");
  if (!(file instanceof File)) throw new HttpError(400, "file 필드가 필요합니다.");
  if (file.size === 0) throw new HttpError(400, "빈 파일입니다.");
  if (file.size > env.maxUploadBytes) throw tooLarge();

  // 확장자가 아니라 파일 내용으로 형식을 판단한다.
  const buf = Buffer.from(await file.arrayBuffer());
  const sniff = sniffFile(buf);
  if (!sniff.ok) throw new HttpError(415, sniff.reason);
  if (!canConvert(sniff.type, target)) {
    const can = ROUTES[sniff.type].map((r) => TYPE_LABEL[r.target]).join(", ");
    throw new HttpError(400, `${TYPE_LABEL[sniff.type]} 파일은 ${can}(으)로만 바꿀 수 있습니다.`);
  }

  await consume(userId, "conversions");
  const id = crypto.randomUUID();
  const filename = (file.name || `document.${sniff.type}`).replace(/[\\/\u0000-\u001f]/g, "_").slice(0, 255);
  const key = `${convPrefix(userId, id)}/source.${sniff.type}`;
  try {
    await getStorage().put(key, buf);
    await sql`
      INSERT INTO conversions (id, user_id, filename, source_type, target_type, size_bytes, source_path)
      VALUES (${id}, ${userId}, ${filename}, ${sniff.type}, ${target}, ${buf.length}, ${key})`;
  } catch (e) {
    await getStorage().deletePrefix(convPrefix(userId, id)).catch(() => {});
    await refund(userId, "conversions");
    throw e;
  }
  return NextResponse.json({ id, filename, sourceType: sniff.type, targetType: target, status: "queued" }, { status: 202 });
});
