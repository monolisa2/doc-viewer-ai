// 로그인하지 않은 사용자가 화면(/docs, /chat, /settings)에 들어오면 로그인 화면으로 보낸다.
// 파일 변환(첫 화면)은 로그인 없이 쓴다.
// API는 여기서 막지 않고 각 핸들러가 401/404를 직접 돌려준다(업로드 본문 크기 제한을 피하기 위해).
import { NextResponse } from "next/server";
import { auth } from "@/auth";

export default auth((req) => {
  if (!req.auth?.user) {
    const url = new URL("/login", req.nextUrl.origin);
    url.searchParams.set("next", req.nextUrl.pathname + req.nextUrl.search);
    return NextResponse.redirect(url);
  }
  return NextResponse.next();
});

export const config = {
  matcher: ["/docs", "/docs/:path*", "/chat", "/chat/:path*", "/settings"],
};
