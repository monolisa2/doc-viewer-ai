"use client";
import { useActionState, useState } from "react";

export default function DeleteAccountForm({
  action, confirmWord,
}: {
  action: (prev: string | null, form: FormData) => Promise<string | null>;
  confirmWord: string;
}) {
  const [error, formAction, pending] = useActionState(action, null);
  const [typed, setTyped] = useState("");
  return (
    <form
      action={formAction}
      onSubmit={(e) => {
        if (!confirm("정말 탈퇴할까요? 모든 문서와 대화 기록이 지워지며 되돌릴 수 없습니다.")) e.preventDefault();
      }}
    >
      <label style={{ display: "block", marginBottom: 6 }}>
        확인을 위해 <b>{confirmWord}</b>를 입력하세요.
      </label>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <input
          name="confirm" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off"
          data-testid="delete-confirm" style={{ padding: "8px 10px", border: "1px solid var(--line)", borderRadius: 8 }}
        />
        <button type="submit" className="btn-danger" disabled={pending || typed.trim() !== confirmWord} data-testid="delete-account-button">
          {pending ? "지우는 중…" : "탈퇴하고 모든 데이터 지우기"}
        </button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
    </form>
  );
}
