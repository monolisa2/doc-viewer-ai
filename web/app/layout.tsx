import type { Metadata, Viewport } from "next";
import Link from "next/link";
import { auth, signOut } from "@/auth";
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
      <body>
        <header className="header">
          <Link href="/" className="brand">문서AI</Link>
          <nav>
            {session?.user && (
              <>
                <Link href="/docs">내 문서</Link>
                <Link href="/chat">질문</Link>
                <Link href="/settings">설정</Link>
              </>
            )}
          </nav>
          {session?.user && (
            <form
              action={async () => {
                "use server";
                await signOut({ redirectTo: "/" });
              }}
            >
              <span className="muted" style={{ marginRight: 8 }}>{session.user.email}</span>
              <button type="submit">로그아웃</button>
            </form>
          )}
        </header>
        {children}
      </body>
    </html>
  );
}
