import { NextResponse } from "next/server";
import { handle, HttpError, requireUserId } from "@/lib/api";
import { deleteAccount, DELETE_CONFIRM_WORD } from "@/lib/account";

export const runtime = "nodejs";

// DELETE /api/account  { confirm: "탈퇴" } — 내 계정과 원본·변환본·조각·대화 기록을 모두 지운다. 되돌릴 수 없다.
export const DELETE = handle(async (req: Request) => {
  const userId = await requireUserId();
  const body = await req.json().catch(() => ({}));
  if (body?.confirm !== DELETE_CONFIRM_WORD) {
    throw new HttpError(400, `확인을 위해 "${DELETE_CONFIRM_WORD}"를 입력해야 합니다.`);
  }
  await deleteAccount(userId);
  return new NextResponse(null, { status: 204 });
});
