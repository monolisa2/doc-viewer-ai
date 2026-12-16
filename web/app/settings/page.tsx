import { redirect } from "next/navigation";
import { auth, signOut } from "@/auth";
import { sql } from "@/lib/db";
import { deleteAccount, DELETE_CONFIRM_WORD } from "@/lib/account";
import DeleteAccountForm from "./DeleteAccountForm";

export const metadata = { title: "설정" };
export const dynamic = "force-dynamic";

async function deleteAccountAction(_prev: string | null, form: FormData): Promise<string | null> {
  "use server";
  const session = await auth();
  const userId = session?.user?.id;
  if (!userId) return "로그인이 필요합니다.";
  if (String(form.get("confirm") ?? "").trim() !== DELETE_CONFIRM_WORD) {
    return `확인을 위해 "${DELETE_CONFIRM_WORD}"를 정확히 입력하세요.`;
  }
  try {
    await deleteAccount(userId);
  } catch (e) {
    console.error("[account] delete failed:", e instanceof Error ? e.message : e);
    return "탈퇴 처리 중 오류가 발생했습니다. 잠시 후 다시 시도하세요.";
  }
  await signOut({ redirectTo: "/?deleted=1" }); // 세션 쿠키를 지우고 시작 화면으로
  return null;
}

export default async function SettingsPage() {
  const session = await auth();
  const userId = session?.user?.id;
  if (!userId) redirect("/?next=/settings");
  const [stats] = await sql<{ docs: number; convs: number }[]>`
    SELECT (SELECT count(*)::int FROM documents WHERE user_id = ${userId}) AS docs,
           (SELECT count(*)::int FROM conversations WHERE user_id = ${userId}) AS convs`;

  return (
    <main className="container" style={{ maxWidth: 720 }}>
      <h1 style={{ margin: "4px 0 16px" }}>설정</h1>
      <section className="card" style={{ marginBottom: 16 }}>
        <h2 style={{ fontSize: 17, margin: "0 0 8px" }}>계정</h2>
        <p style={{ margin: 0 }}>{session?.user?.email}</p>
        <p className="muted" style={{ margin: "6px 0 0" }}>
          올린 문서 {stats.docs}개 · 대화 {stats.convs}개
        </p>
      </section>
      <section className="card" data-testid="delete-account">
        <h2 style={{ fontSize: 17, margin: "0 0 8px" }} className="error">회원 탈퇴</h2>
        <p style={{ margin: "0 0 8px" }}>탈퇴하면 아래 데이터가 바로, 모두 지워지며 되돌릴 수 없습니다.</p>
        <ul style={{ margin: "0 0 12px", paddingLeft: 20 }}>
          <li>올린 문서의 원본 파일과 PDF 변환본</li>
          <li>검색용 문서 조각과 요약·키워드</li>
          <li>질문·답변 대화 기록</li>
          <li>계정 정보(이메일, Google 로그인 연결)와 사용량 기록</li>
        </ul>
        <DeleteAccountForm action={deleteAccountAction} confirmWord={DELETE_CONFIRM_WORD} />
      </section>
    </main>
  );
}
