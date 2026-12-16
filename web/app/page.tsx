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
        <h1>문서를 올리면<br />보고, 묻고, 요약까지</h1>
        <p className="lead">
          PDF·한글·워드·엑셀 파일을 웹에서 바로 열어 보고, 내 문서 전체에 질문하면 <b>근거가 된 쪽</b>이 달린 답을 받습니다.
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
          <div className="feature-icon" aria-hidden>📄</div>
          <h2>설치 없이 바로 보기</h2>
          <p>한글 문서도 브라우저에서 열립니다. 쪽 썸네일, 문서 안 찾기, 폭 맞춤을 지원합니다.</p>
        </div>
        <div className="feature">
          <div className="feature-icon" aria-hidden>💬</div>
          <h2>출처가 달린 답</h2>
          <p>여러 문서에 한꺼번에 묻고, 답에 붙은 쪽 번호를 누르면 원문 그 쪽으로 이동합니다.</p>
        </div>
        <div className="feature">
          <div className="feature-icon" aria-hidden>📝</div>
          <h2>자동 요약·핵심어</h2>
          <p>올리면 몇십 초 안에 요약과 핵심어가 만들어져 문서를 다 읽지 않아도 내용을 압니다.</p>
        </div>
      </section>
      <p className="muted fineprint">
        {env.llmProvider === "mock"
          ? "시험용 설정이라 문서 내용을 외부 AI로 보내지 않습니다."
          : `요약과 답변을 만들기 위해 문서 내용 일부가 외부 AI API(${env.llmProviderLabel}${env.embeddingProvider === "local" ? "" : ", 임베딩 API"})로 전송됩니다.`}
        <br />
        <Link href="/privacy">개인정보 처리방침</Link> · <Link href="/terms">이용약관</Link>
      </p>
    </main>
  );
}
