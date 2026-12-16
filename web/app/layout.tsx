import type { Metadata, Viewport } from "next";
import Link from "next/link";
import { auth, signOut } from "@/auth";
import NavLinks from "@/components/NavLinks";
import "./globals.css";

export const metadata: Metadata = {
  title: "문서 뷰어 + AI 검색·요약",
  description: "PDF·한글·워드·엑셀을 웹에서 보고, 내 문서에 질문하면 출처가 달린 답을 받습니다.",
};
export const viewport: Viewport = { width: "device-width", initialScale: 1 };

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const session = await auth();
  return (
    <html lang="ko">
      <head>
        {/* 본문에 가장 많이 쓰는 굵기 두 개는 미리 받는다(글꼴 바뀜 깜빡임을 줄임). */}
        <link rel="preload" href="/fonts/Freesentation-4Regular.woff2" as="font" type="font/woff2" crossOrigin="" />
        <link rel="preload" href="/fonts/Freesentation-6SemiBold.woff2" as="font" type="font/woff2" crossOrigin="" />
      </head>
      <body>
        <header className="header">
          <Link href="/" className="brand">문서<b>AI</b></Link>
          <nav>
            {session?.user && <NavLinks />}
          </nav>
          {session?.user && (
            <form
              className="who"
              action={async () => {
                "use server";
                await signOut({ redirectTo: "/" });
              }}
            >
              <span className="muted email">{session.user.email}</span>
              <button type="submit">로그아웃</button>
            </form>
          )}
        </header>
        {children}
      </body>
    </html>
  );
}
