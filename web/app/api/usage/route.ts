import { NextResponse } from "next/server";
import { handle, requireUserId } from "@/lib/api";
import { remaining } from "@/lib/usage";

export const runtime = "nodejs";

// GET /api/usage — 오늘 남은 질문·업로드 횟수
export const GET = handle(async () => {
  const userId = await requireUserId();
  return NextResponse.json(await remaining(userId));
});
