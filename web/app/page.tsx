import Link from "next/link";
import { redirect } from "next/navigation";
import { auth, signIn } from "@/auth";
import { env } from "@/lib/env";

// 로그인 뒤 돌아갈 주소는 이 사이트 안의 경로만 허용한다("//host", "/\\host" 같은 외부 주소 차단).
const safeNext = (next?: string) =>
  next && /^\/(?![\/\\])/.test(next) && !/[\u0000-\u001f\\]/.test(next) ? next : "/docs";

export default async function Home({ searchParams }: { searchParams: Promise<{ next?: string; deleted?: string }> }) {
  const session = await auth();
  const { next, deleted } = await searchParams;
  const target = safeNext(next);
  if (session?.user) redirect(target);

  return (
    <main className="hero">
      {deleted === "1" && (
        <p className="card" role="status" data-testid="deleted-notice" style={{ marginBottom: 20 }}>
          탈퇴가 끝났습니다. 계정과 문서·대화 기록을 모두 지웠습니다.
        </p>
      )}
      <h1>문서를 올리면 보고, 묻고, 요약까지</h1>
      <p className="muted">
        PDF·한글(HWP·HWPX)·워드·엑셀 파일을 웹에서 바로 보고, 내 문서 전체에 질문하면 출처 쪽이 달린 답을 받습니다.
      </p>
      <form
        action={async () => {
          "use server";
          await signIn("google", { redirectTo: target });
        }}
        style={{ margin: "28px 0 12px" }}
      >
        <button type="submit" className="btn-primary" style={{ padding: "10px 20px" }}>Google로 시작하기</button>
      </form>
      {env.devLogin && (
        <form
          action={async (fd: FormData) => {
            "use server";
            await signIn("dev", { email: String(fd.get("email") ?? ""), redirectTo: target });
          }}
          style={{ display: "flex", gap: 8, justifyContent: "center", marginBottom: 12 }}
        >
          <input name="email" type="email" placeholder="개발용 로그인 이메일" required />
          <button type="submit">개발용 로그인</button>
        </form>
      )}
      <p className="muted" style={{ fontSize: 13 }}>
        올린 문서의 내용은 검색과 답변 생성을 위해 외부 AI API(Anthropic Claude{env.embeddingProvider === "local" ? "" : ", 임베딩 API"})로 전송됩니다.
        <br />
        <Link href="/privacy">개인정보 처리방침</Link> · <Link href="/terms">이용약관</Link>
      </p>
    </main>
  );
}
