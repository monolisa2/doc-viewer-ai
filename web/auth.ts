import NextAuth from "next-auth";
import type { Provider } from "next-auth/providers";
import Google from "next-auth/providers/google";
import Credentials from "next-auth/providers/credentials";
import { DrizzleAdapter } from "@auth/drizzle-adapter";
import { eq } from "drizzle-orm";
import { db } from "@/lib/db";
import { accounts, sessions, users, verificationTokens } from "@/lib/schema";
import { env } from "@/lib/env";

const providers: Provider[] = [Google]; // AUTH_GOOGLE_ID / AUTH_GOOGLE_SECRET 를 자동으로 읽는다.

// 개발·자동 테스트 전용 로그인. AUTH_DEV_LOGIN=1 일 때만 켜진다. 운영 .env 에는 넣지 않는다.
if (env.devLogin) {
  providers.push(
    Credentials({
      id: "dev",
      name: "개발용 로그인",
      credentials: { email: { label: "이메일", type: "email" } },
      async authorize(credentials) {
        const email = String(credentials?.email ?? "").trim().toLowerCase();
        if (!/^[^@\s]+@[^@\s]+$/.test(email)) return null;
        const [existing] = await db.select().from(users).where(eq(users.email, email));
        if (existing) return existing;
        const [created] = await db.insert(users).values({ email, name: email.split("@")[0] }).returning();
        return created;
      },
    }),
  );
}

export const { handlers, auth, signIn, signOut } = NextAuth({
  adapter: DrizzleAdapter(db, {
    usersTable: users,
    accountsTable: accounts,
    sessionsTable: sessions,
    verificationTokensTable: verificationTokens,
  }),
  // Credentials(개발용)와 함께 쓰기 위해 JWT 세션을 쓴다. 사용자·계정은 DB에 저장된다.
  session: { strategy: "jwt" },
  trustHost: true,
  providers,
  pages: { signIn: "/" },
  callbacks: {
    jwt({ token, user }) {
      if (user?.id) token.sub = user.id;
      return token;
    },
    session({ session, token }) {
      if (token.sub) session.user.id = token.sub;
      return session;
    },
  },
});
