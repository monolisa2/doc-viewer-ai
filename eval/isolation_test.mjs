// 사용자 격리 테스트: 사용자 A의 세션으로 사용자 B의 문서·대화에 접근하면 모두 404가 나오고,
// A의 답변·출처에 B의 문서 내용이 나오지 않는지 확인한다.
// 실행: node eval/isolation_test.mjs [--base http://localhost:3000]
//  - AUTH_DEV_LOGIN=1 서버: 새 사용자 둘을 만들어 쓴다.
//  - 운영 서버: SESSION_COOKIE_A, SESSION_COOKIE_B 환경 변수에 서로 다른 계정의 세션 쿠키를 넣는다.
import fs from "node:fs";
import path from "node:path";
import { Client } from "./client.mjs";

const args = Object.fromEntries(process.argv.slice(2).join(" ").split("--").filter(Boolean).map((s) => s.trim().split(/\s+/)));
const samples = path.join(import.meta.dirname, "..", "samples");
const A = new Client(args.base, process.env.SESSION_COOKIE_A ?? null);
const B = new Client(args.base, process.env.SESSION_COOKIE_B ?? null);
const t = Date.now();
await A.login(`iso-a-${t}@example.com`);
await B.login(`iso-b-${t}@example.com`);
if (A.userId === B.userId) throw new Error("A와 B가 같은 사용자입니다.");

async function ensureDoc(c, name) {
  const docs = (await c.json("/api/documents")).body.documents;
  const found = docs.find((d) => d.filename === name && d.status === "ready");
  if (found) return found;
  const up = await c.upload(name, fs.readFileSync(path.join(samples, name)));
  if (up.status !== 202) throw new Error(`upload ${name}: ${up.status}`);
  return (await c.waitReady(up.body.id)).body.document;
}

// A는 취업규칙, B는 회의록만 가진다. 회의록에만 있는 내용: "채용 4명 승인", "재택근무 유지".
const docA = await ensureDoc(A, "취업규칙_한빛데이터_가상.pdf");
const docB = await ensureDoc(B, "회의록_가상.hwp");
const qB = await B.chat("1월 경영회의에서 채용을 승인한 인원은 몇 명인가요?");
if (!qB.conversationId) throw new Error("B의 대화를 만들지 못했습니다.");

const results = [];
const check = (name, ok, detail = "") => results.push({ name, ok, detail });
// 대조군: 같은 질문으로 B 자신은 자기 문서를 찾는다(개발 모드에서만 검색 결과를 볼 수 있음).
if (qB.retrieved) check("대조군: B의 질문은 B 문서를 검색함", qB.retrieved.some((s) => s.filename === docB.filename));
const status = async (p, init) => (await A.req(p, init)).status;

check("B 문서 조회 GET /api/documents/:id", (await status(`/api/documents/${docB.id}`)) === 404);
check("B 원본 다운로드", (await status(`/api/documents/${docB.id}/file?download=1`)) === 404);
check("B 변환 PDF 다운로드", (await status(`/api/documents/${docB.id}/file?variant=pdf`)) === 404);
check("B 문서 다시 시도", (await status(`/api/documents/${docB.id}/retry`, { method: "POST" })) === 404);
check("B 문서 삭제", (await status(`/api/documents/${docB.id}`, { method: "DELETE" })) === 404);
check("B 문서 지정 질문", (await A.chat("회의 결과를 알려주세요", { documentIds: [docB.id] })).status === 404);
check("A+B 문서 지정 질문", (await A.chat("회의 결과를 알려주세요", { documentIds: [docA.id, docB.id] })).status === 404);
check("B 대화 이어서 질문", (await A.chat("더 알려주세요", { conversationId: qB.conversationId })).status === 404);
check("B 대화 조회", (await status(`/api/conversations/${qB.conversationId}`)) === 404);
check("B 대화 이름 바꾸기", (await status(`/api/conversations/${qB.conversationId}`, {
  method: "PATCH", headers: { "content-type": "application/json" }, body: JSON.stringify({ title: "탈취" }),
})) === 404);
check("B 대화 삭제", (await status(`/api/conversations/${qB.conversationId}`, { method: "DELETE" })) === 404);
check("B 대화 답 다시 만들기", (await A.chat(undefined, { conversationId: qB.conversationId, regenerate: true })).status === 404);
check("B 문서 뷰어 화면 /docs/:id", (await status(`/docs/${docB.id}`)) === 404);
const listA = (await A.json("/api/documents")).body.documents;
check("A 문서 목록에 B 문서 없음", !listA.some((d) => d.id === docB.id));
const convA = (await A.json("/api/conversations")).body.conversations ?? [];
check("A 대화 목록에 B 대화 없음", !convA.some((c) => c.id === qB.conversationId));

// B 문서에만 있는 내용을 A가 물어도 B의 내용·출처가 나오지 않아야 한다.
for (const q of ["1월 경영회의에서 채용을 승인한 인원은 몇 명인가요?", "경영회의에서 재택근무 제도를 어떻게 결정했나요?"]) {
  const r = await A.chat(q);
  const leakedCitation = (r.citations ?? []).some((c) => c.documentId === docB.id || c.filename === docB.filename);
  const leakedRetrieval = (r.retrieved ?? []).some((s) => s.filename === docB.filename);
  const leakedText = /회의록|채용\s*4\s*명|4명을?\s*승인/.test(r.answer ?? "");
  check(`A 질문 "${q.slice(0, 18)}…"에 B 내용 없음`, r.status === 200 && !leakedCitation && !leakedRetrieval && !leakedText,
    (r.answer ?? r.error ?? "").replace(/\s+/g, " ").slice(0, 60));
}

// 다른 사이트에서 A의 쿠키로 보낸 요청(CSRF)은 거절한다.
check("다른 출처 Origin 의 업로드 거절(403)", (await A.req("/api/documents", {
  method: "POST", headers: { origin: "https://evil.example" }, body: new FormData(),
})).status === 403);
check("다른 출처 Origin 의 질문 거절(403)", (await A.req("/api/chat", {
  method: "POST", headers: { origin: "https://evil.example", "content-type": "application/json" }, body: JSON.stringify({ question: "x" }),
})).status === 403);

// A의 시도 뒤에도 B의 문서는 그대로 남아 있어야 한다.
check("B 문서는 그대로 남아 있음", (await B.json(`/api/documents/${docB.id}`)).status === 200);
{
  const c = await B.json(`/api/conversations/${qB.conversationId}`);
  check("B 대화는 이름·메시지 그대로", c.status === 200 && c.body.conversation.title !== "탈취" && c.body.messages.length === 2);
}

// A가 탈퇴해도 B의 문서·대화는 그대로다(개발 로그인으로 만든 테스트 계정일 때만 — 운영 계정은 지우지 않는다).
if (!process.env.SESSION_COOKIE_A) {
  const del = await A.req("/api/account", { method: "DELETE", headers: { "content-type": "application/json" }, body: JSON.stringify({ confirm: "탈퇴" }) });
  check("A 탈퇴 204", del.status === 204);
  check("A 탈퇴 뒤 B 문서·대화 그대로",
    (await B.json(`/api/documents/${docB.id}`)).status === 200 && (await B.json(`/api/conversations/${qB.conversationId}`)).status === 200);
  check("A 탈퇴 뒤 A의 옛 세션으로 B 문서 접근 불가", (await A.json(`/api/documents/${docB.id}`)).status === 401);
}

for (const r of results) console.log(`${r.ok ? "PASS" : "FAIL"}  ${r.name}${r.detail ? `  (${r.detail})` : ""}`);
const failed = results.filter((r) => !r.ok).length;
console.log(`\n${results.length - failed}/${results.length} 통과`);
process.exitCode = failed ? 1 : 0;
