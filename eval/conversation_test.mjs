// 대화 관리 API 점검: 이름 바꾸기, 답 다시 만들기(마지막 답만 바뀜), 삭제.
// 사용: node eval/conversation_test.mjs --base http://localhost:3000   (AUTH_DEV_LOGIN=1 필요)
import { Client } from "./client.mjs";

const args = Object.fromEntries(process.argv.slice(2).join(" ").split("--").filter(Boolean).map((s) => s.trim().split(/\s+/)));
const C = new Client(args.base ?? "http://localhost:3000", process.env.SESSION_COOKIE ?? null);
await C.login(`conv-${Date.now()}@example.com`);
const results = [];
const check = (name, ok, detail = "") => results.push({ name, ok, detail });
const patch = (id, title) => C.json(`/api/conversations/${id}`, {
  method: "PATCH", headers: { "content-type": "application/json" }, body: JSON.stringify({ title }),
});

const q1 = await C.chat("첫 질문입니다");
check("새 대화 만들기", q1.status === 200 && !!q1.conversationId, q1.error);
const id = q1.conversationId;
const q2 = await C.chat("두 번째 질문입니다", { conversationId: id });
check("이어서 질문", q2.status === 200);

let r = await patch(id, "  새   이름  ");
check("이름 바꾸기 200 + 공백 정리", r.status === 200 && r.body.conversation.title === "새 이름", JSON.stringify(r.body));
check("빈 이름 거절 400", (await patch(id, "   ")).status === 400);
check("너무 긴 이름 거절 400", (await patch(id, "가".repeat(101))).status === 400);
check("잘못된 id 404", (await patch("not-a-uuid", "x")).status === 404);
const list = (await C.json("/api/conversations")).body.conversations;
check("목록에 바뀐 이름", list.some((c) => c.id === id && c.title === "새 이름"));

const before = (await C.json(`/api/conversations/${id}`)).body.messages;
const regen = await C.chat(undefined, { conversationId: id, regenerate: true });
check("다시 만들기 스트림 200", regen.status === 200 && !regen.error, regen.error);
const after = (await C.json(`/api/conversations/${id}`)).body.messages;
check("다시 만들기: 메시지 수 그대로(4)", before.length === 4 && after.length === 4, `${before.length}→${after.length}`);
check("다시 만들기: 앞 메시지와 마지막 질문은 그대로",
  after.slice(0, 3).every((m, i) => m.id === before[i].id && m.content === before[i].content));
check("다시 만들기: 마지막 답 id 유지", after[3].id === before[3].id && after[3].role === "assistant");
check("대화 없이 다시 만들기 400", (await C.chat(undefined, { regenerate: true })).status === 400);
check("빈 질문 400", (await C.chat("   ")).status === 400);

const q3 = await C.chat("지울 대화");
check("삭제 204", (await C.req(`/api/conversations/${q3.conversationId}`, { method: "DELETE" })).status === 204);
check("삭제 뒤 조회 404", (await C.json(`/api/conversations/${q3.conversationId}`)).status === 404);
check("두 번 삭제 404", (await C.req(`/api/conversations/${q3.conversationId}`, { method: "DELETE" })).status === 404);
check("삭제 뒤 이어서 질문 404", (await C.chat("더", { conversationId: q3.conversationId })).status === 404);
check("다른 대화는 남아 있음", (await C.json(`/api/conversations/${id}`)).status === 200);

await C.req("/api/account", { method: "DELETE", headers: { "content-type": "application/json" }, body: JSON.stringify({ confirm: "탈퇴" }) });
for (const r of results) console.log(`${r.ok ? "PASS" : "FAIL"}  ${r.name}${r.ok || !r.detail ? "" : "  — " + r.detail}`);
const failed = results.filter((r) => !r.ok).length;
console.log(`\n${results.length - failed}/${results.length} 통과`);
process.exit(failed ? 1 : 0);
