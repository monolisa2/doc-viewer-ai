import { NextResponse } from "next/server";
import { auth } from "@/auth";

export class HttpError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** 로그인한 사용자 ID. 없으면 401. 모든 API 핸들러가 가장 먼저 호출한다. */
export async function requireUserId(): Promise<string> {
  const session = await auth();
  const id = session?.user?.id;
  if (!id) throw new HttpError(401, "로그인이 필요합니다.");
  return id;
}

export const notFound = () => new HttpError(404, "찾을 수 없습니다.");

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export const isUuid = (s: string) => UUID_RE.test(s);

export function jsonError(e: unknown) {
  if (e instanceof HttpError) return NextResponse.json({ error: e.message }, { status: e.status });
  console.error("[api] unexpected error:", e instanceof Error ? e.message : e);
  return NextResponse.json({ error: "서버 오류가 발생했습니다." }, { status: 500 });
}

/** 핸들러를 감싸 HttpError 를 JSON 응답으로 바꾼다. */
export function handle<A extends unknown[]>(fn: (...args: A) => Promise<Response>) {
  return async (...args: A) => {
    try {
      return await fn(...args);
    } catch (e) {
      return jsonError(e);
    }
  };
}
