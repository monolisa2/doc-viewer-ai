import { NextResponse } from "next/server";
import { auth } from "@/auth";
import { sql } from "@/lib/db";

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
  // JWT 세션이라 탈퇴한 계정의 토큰이 남아 있을 수 있다. 계정이 DB에 있는지 매번 확인한다.
  const [user] = await sql`SELECT 1 FROM users WHERE id = ${id}`;
  if (!user) throw new HttpError(401, "로그인이 필요합니다.");
  return id;
}

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

/** 상태를 바꾸는 요청은 같은 출처에서 온 것만 받는다(쿠키 SameSite=Lax 에 더한 CSRF 방어). */
export function assertSameOrigin(req: Request) {
  if (SAFE_METHODS.has(req.method)) return;
  const origin = req.headers.get("origin");
  if (!origin) return; // 브라우저가 아닌 클라이언트(평가 스크립트 등). 세션 쿠키는 따로 필요하다.
  const host = req.headers.get("x-forwarded-host") ?? req.headers.get("host");
  let originHost: string;
  try {
    originHost = new URL(origin).host;
  } catch {
    throw new HttpError(403, "허용되지 않은 요청입니다.");
  }
  if (!host || originHost !== host) throw new HttpError(403, "허용되지 않은 요청입니다.");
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
      if (args[0] instanceof Request) assertSameOrigin(args[0]);
      return await fn(...args);
    } catch (e) {
      return jsonError(e);
    }
  };
}
