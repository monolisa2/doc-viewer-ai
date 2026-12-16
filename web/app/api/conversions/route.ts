import { NextResponse } from "next/server";
import { handle, HttpError } from "@/lib/api";
import { sql } from "@/lib/db";
import { env } from "@/lib/env";
import { sniffFile } from "@/lib/filetype";
import { canConvert, ROUTES, TYPE_LABEL } from "@/lib/convert";
import { convPrefix, getStorage } from "@/lib/storage";
import { consume, consumeGuest, refund, refundGuest, remaining, remainingGuest } from "@/lib/usage";
import { getOwner, guestUsageKey, ownerCond, type Owner } from "@/lib/owner";
import { CONV_COLUMNS } from "@/lib/conversions";

export const runtime = "nodejs";

async function usageOf(o: Owner | null) {
  if (o?.kind === "user") return (await remaining(o.id)).conversions;
  if (o) return remainingGuest(await guestUsageKey(o));
  return { used: 0, limit: env.dailyGuestConversionLimit, remaining: env.dailyGuestConversionLimit };
}

// GET /api/conversions — 내 변환 목록(최근 24시간, 최신순)과 오늘 남은 변환 수. 로그인 없이도 쓴다.
export const GET = handle(async () => {
  const owner = await getOwner(false);
  const rows = owner
    ? await sql`SELECT ${CONV_COLUMNS} FROM conversions WHERE ${ownerCond(owner)} ORDER BY created_at DESC LIMIT 100`
    : [];
  return NextResponse.json({ conversions: rows, usage: await usageOf(owner), guest: owner?.kind !== "user" });
});

const tooLarge = () => new HttpError(413, `파일이 너무 큽니다. 파일당 ${env.maxUploadBytes / 1024 / 1024}MB까지 변환할 수 있습니다.`);

// POST /api/conversions — multipart(file, target). 형식을 확인하고 변환 작업으로 등록한다. 202.
export const POST = handle(async (req: Request) => {
  const owner = (await getOwner(true))!;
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

  const usageKey = owner.kind === "guest" ? await guestUsageKey(owner) : null;
  if (usageKey) await consumeGuest(usageKey);
  else await consume(owner.id, "conversions");
  const id = crypto.randomUUID();
  const filename = (file.name || `document.${sniff.type}`).replace(/[\\/\u0000-\u001f]/g, "_").slice(0, 255);
  const key = `${convPrefix(owner.prefix, id)}/source.${sniff.type}`;
  const userId = owner.kind === "user" ? owner.id : null;
  const guestId = owner.kind === "guest" ? owner.id : null;
  try {
    await getStorage().put(key, buf);
    await sql`
      INSERT INTO conversions (id, user_id, guest_id, filename, source_type, target_type, size_bytes, source_path)
      VALUES (${id}, ${userId}, ${guestId}, ${filename}, ${sniff.type}, ${target}, ${buf.length}, ${key})`;
  } catch (e) {
    await getStorage().deletePrefix(convPrefix(owner.prefix, id)).catch(() => {});
    if (usageKey) await refundGuest(usageKey);
    else await refund(owner.id, "conversions");
    throw e;
  }
  return NextResponse.json({ id, filename, sourceType: sniff.type, targetType: target, status: "queued" }, { status: 202 });
});
