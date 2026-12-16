import Link from "next/link";
import { redirect } from "next/navigation";
import { auth, signIn } from "@/auth";
import { env } from "@/lib/env";

// 로그인 뒤 돌아갈 주소는 이 사이트 안의 경로만 허용한다("//host", "/\\host" 같은 외부 주소 차단).
const safeNext = (next?: string) =>
  next && /^\/(?![\/\\])/.test(next) && !/[\u0000-\u001f\\]/.test(next) ? next : "/convert";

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
        <h1>워드·PDF·한글<br />서로 바로 바꾸기</h1>
        <p className="lead">
          파일을 올리고 원하는 형식을 고르면 끝. <b>워드 → PDF·한글, PDF → 워드·한글, 한글 → PDF·워드</b>까지
          설치 없이 브라우저에서 바꿉니다. 문서 보기와 AI 질문도 함께 쓸 수 있습니다.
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
          <div className="feature-icon" aria-hidden>⇄</div>
          <h2>형식 변환</h2>
          <p>워드·엑셀·PDF·한글(HWP·HWPX)을 서로 바꿉니다. 여러 파일을 한 번에 올리고 끝나면 내려받기만 하면 됩니다.</p>
        </div>
        <div className="feature">
          <div className="feature-icon" aria-hidden>📄</div>
          <h2>설치 없이 바로 보기</h2>
          <p>한글 문서도 브라우저에서 열립니다. 쪽 썸네일, 문서 안 찾기, 폭 맞춤을 지원합니다.</p>
        </div>
        <div className="feature">
          <div className="feature-icon" aria-hidden>💬</div>
          <h2>요약·출처 달린 답</h2>
          <p>올린 문서는 자동으로 요약되고, 질문하면 근거가 된 쪽 번호가 붙은 답을 받습니다.</p>
        </div>
      </section>
      <p className="muted fineprint">
        파일 변환은 이 서버 안에서만 처리합니다.{" "}
        {env.llmProvider === "mock"
          ? "시험용 설정이라 \"내 문서\"에 올린 문서 내용도 외부 AI로 보내지 않습니다."
          : `"내 문서"에 올린 문서의 내용은 검색과 답변 생성을 위해 외부 AI API(${env.llmProviderLabel}${env.embeddingProvider === "local" ? "" : ", 임베딩 API"})로 전송됩니다.`}
        <br />
        <Link href="/privacy">개인정보 처리방침</Link> · <Link href="/terms">이용약관</Link>
      </p>
    </main>
  );
}
