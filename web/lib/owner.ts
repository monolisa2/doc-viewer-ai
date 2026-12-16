// 파일 변환의 주인. 로그인했으면 회원, 아니면 비회원(브라우저 쿠키)이다.
// 비회원 쿠키에는 추측할 수 없는 무작위 값을 두고, DB·파일 경로에는 그 해시만 남긴다.
import crypto from "node:crypto";
import { cookies, headers } from "next/headers";
import { auth } from "@/auth";
import { sql } from "./db";
import { HttpError } from "./api";

export const GUEST_COOKIE = "docai_guest";
const sha = (s: string) => crypto.createHash("sha256").update(s).digest("hex");

export type Owner =
  | { kind: "user"; id: string; prefix: string }
  | { kind: "guest"; id: string; prefix: string };

/** create=false 이고 비회원 쿠키도 없으면 null(아직 변환한 적 없는 방문자). */
export async function getOwner(create: boolean): Promise<Owner | null> {
  const session = await auth();
  const uid = session?.user?.id;
  if (uid) {
    const [user] = await sql`SELECT 1 FROM users WHERE id = ${uid}`;
    if (!user) throw new HttpError(401, "로그인이 만료되었습니다. 다시 로그인해 주세요.");
    return { kind: "user", id: uid, prefix: uid };
  }
  const jar = await cookies();
  let token = jar.get(GUEST_COOKIE)?.value;
  if (!token || !/^[A-Za-z0-9_-]{43}$/.test(token)) {
    if (!create) return null;
    token = crypto.randomBytes(32).toString("base64url");
    jar.set(GUEST_COOKIE, token, {
      httpOnly: true, sameSite: "lax", path: "/", maxAge: 60 * 60 * 24 * 7,
      secure: process.env.NODE_ENV === "production" && (process.env.AUTH_URL ?? "").startsWith("https://"),
    });
  }
  const id = sha(token);
  return { kind: "guest", id, prefix: `guests/${id}` };
}

/** WHERE 절에 넣을 주인 조건. */
export const ownerCond = (o: Owner) => (o.kind === "user" ? sql`user_id = ${o.id}` : sql`guest_id = ${o.id}`);

/** 비회원 한도에 쓰는 키: 접속 IP(Cloudflare Tunnel 의 CF-Connecting-IP, 또는 Caddy·Next 서버가 붙인 X-Forwarded-For 첫 값), 없으면 비회원 ID. */
export async function guestUsageKey(o: Owner) {
  const h = await headers();
  // cf-connecting-ip: Cloudflare Tunnel(cloudflared) 뒤에서 실제 접속 IP
  const ip = h.get("cf-connecting-ip")?.trim() || h.get("x-forwarded-for")?.split(",")[0]?.trim() || h.get("x-real-ip")?.trim();
  return ip ? `ip:${sha(ip)}` : `g:${o.id}`;
}
