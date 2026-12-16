import Link from "next/link";
import { redirect } from "next/navigation";
import { auth, signIn } from "@/auth";
import { env } from "@/lib/env";

// 로그인 뒤 돌아갈 주소는 이 사이트 안의 경로만 허용한다("//host", "/\\host" 같은 외부 주소 차단).
const safeNext = (next?: string) =>
  next && /^\/(?![\/\\])/.test(next) && !/[\u0000-\u001f\\]/.test(next) ? next : "/docs";

export const metadata = { title: "로그인" };

export default async function LoginPage({ searchParams }: { searchParams: Promise<{ next?: string; deleted?: string }> }) {
  const session = await auth();
  const { next, deleted } = await searchParams;
  const target = safeNext(next);
  if (session?.user) redirect(target);

  return (
    <main className="landing">
      {deleted === "1" && (
        <p className="card notice" role="status" data-testid="deleted-notice">
          탈퇴가 끝났습니다. 계정과 문서·대화 기록을 모두 지웠습니다.
        </p>
      )}
      <section className="landing-hero">
        <div className="format-chips" aria-label="지원 형식">
          {["PDF", "HWP", "HWPX", "DOCX", "XLSX"].map((f) => (
            <span key={f} className={`badge type-${f.toLowerCase()}`}>{f}</span>
          ))}
        </div>
        <h1>로그인하면 할 수 있는 일</h1>
        <p className="lead">
          <b>파일 변환은 로그인 없이</b> <Link href="/">첫 화면</Link>에서 바로 쓸 수 있어요.
          <br />
          로그인하면 문서를 내 보관함에 모아 두고, <b>AI에게 문서 내용을 물어볼 수 있어요.</b>
        </p>
        <div className="login-box">
          <form
            action={async () => {
              "use server";
              await signIn("google", { redirectTo: target });
            }}
          >
            <button type="submit" className="btn-primary btn-large">Google로 시작하기</button>
          </form>
          {env.devLogin && (
            <form
              className="dev-login"
              action={async (fd: FormData) => {
                "use server";
                await signIn("dev", { email: String(fd.get("email") ?? ""), redirectTo: target });
              }}
            >
              <input name="email" type="email" placeholder="개발용 로그인 이메일" required aria-label="개발용 로그인 이메일" />
              <button type="submit">개발용 로그인</button>
            </form>
          )}
        </div>
      </section>
      <section className="features">
        <div className="feature">
          <div className="feature-icon" aria-hidden>🗂️</div>
          <h2>내 문서 보관함</h2>
          <p>올린 문서가 지워지지 않고 계속 남아요. 나만 볼 수 있고, 이름으로 찾을 수 있어요.</p>
        </div>
        <div className="feature">
          <div className="feature-icon" aria-hidden>📄</div>
          <h2>프로그램 없이 열어 보기</h2>
          <p>한글 프로그램이 없어도 한글 문서를 브라우저에서 바로 볼 수 있어요.</p>
        </div>
        <div className="feature">
          <div className="feature-icon" aria-hidden>💬</div>
          <h2>AI에게 문서 질문하기</h2>
          <p>"이 계약서 계약 기간이 언제야?"처럼 물으면 올린 문서에서 답을 찾아, 몇 쪽에 있는지와 함께 알려 줘요.</p>
        </div>
      </section>
      <p className="muted fineprint">
        파일 변환은 이 서버 밖으로 파일을 보내지 않아요.{" "}
        {env.llmProvider === "mock"
          ? "지금은 시험용 설정이라 AI 질문 기능도 문서 내용을 밖으로 보내지 않아요."
          : `AI 질문 기능은 답을 만들기 위해 올린 문서의 내용을 AI 회사(${env.llmProviderLabel}${env.embeddingProvider === "local" ? "" : " 등"})의 서버로 보냅니다.`}
        <br />
        <Link href="/privacy">개인정보 처리방침</Link> · <Link href="/terms">이용약관</Link>
      </p>
    </main>
  );
}
