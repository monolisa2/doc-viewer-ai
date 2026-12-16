// 회원 탈퇴: 계정과 그 계정이 만든 모든 데이터를 지운다.
// DB는 users 행을 지우면 외래 키 ON DELETE CASCADE 로 문서·조각·대화·메시지·사용량·로그인 연결(accounts)이
// 함께 지워진다. 파일(원본·변환본)은 사용자 디렉터리 통째로 지운다.
import { sql } from "./db";
import { getStorage, userPrefix } from "./storage";

export const DELETE_CONFIRM_WORD = "탈퇴";

export async function deleteAccount(userId: string): Promise<void> {
  const rows = await sql`DELETE FROM users WHERE id = ${userId} RETURNING id`;
  if (rows.length === 0) return;
  // DB를 먼저 지운다: 파일 삭제가 실패해도 다시 로그인하거나 데이터를 볼 수 없고, 남은 파일은 아래에서 다시 시도한다.
  // 처리 중이던 문서의 변환본은 워커가 문서가 사라진 것을 보고 직접 지운다(worker/app/main.py).
  await getStorage().deletePrefix(userPrefix(userId));
}
