// 삭제 테스트: 문서 삭제와 회원 탈퇴 뒤에 그 데이터가 API·DB·파일 볼륨 어디에도 남지 않는지 확인한다.
// 실행: node eval/deletion_test.mjs [--base http://localhost:3000] [--docker]
//  --docker : 같은 컴퓨터의 docker compose 로 DB 행과 파일 볼륨까지 직접 확인한다(로컬 전용).
//  AUTH_DEV_LOGIN=1 서버에서 새 사용자를 만들어 쓴다. 운영 서버에서는 돌리지 않는다(계정을 실제로 지운다).
import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { Client } from "./client.mjs";

const argv = process.argv.slice(2);
const base = argv.includes("--base") ? argv[argv.indexOf("--base") + 1] : undefined;
const useDocker = argv.includes("--docker");
const root = path.join(import.meta.dirname, "..");
const sample = (n) => fs.readFileSync(path.join(root, "samples", n));

const compose = (...args) => execFileSync("docker", ["compose", ...args], { cwd: root, encoding: "utf8" }).trim();
const psql = (q) => compose("exec", "-T", "db", "psql", "-U", process.env.POSTGRES_USER || "docai", "-d", process.env.POSTGRES_DB || "docai", "-tAc", q);
const fileExists = (p) => compose("exec", "-T", "web", "sh", "-c", `test -e /data/files/${p} && echo yes || echo no`) === "yes";

const results = [];
const check = (name, ok, detail = "") => results.push({ name, ok: Boolean(ok), detail });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const t = Date.now();

// ── 1) 문서 삭제 ───────────────────────────────────────────────
const a = new Client(base, null);
await a.login(`del-doc-${t}@example.com`);
const up = await a.upload("용역계약서_가상.docx", sample("용역계약서_가상.docx"));
const doc = (await a.waitReady(up.body.id)).body.document;
check("문서 업로드 후 ready", doc.status === "ready");
const q = await a.chat("계약금액은 얼마인가요?");
const cited = (q.citations ?? []).some((c) => c.documentId === doc.id);
if (useDocker) check("삭제 전: 조각·원본·변환본 있음",
  Number(psql(`SELECT count(*) FROM chunks WHERE document_id='${doc.id}'`)) > 0 &&
  fileExists(`${a.userId}/${doc.id}/original.docx`) && fileExists(`${a.userId}/${doc.id}/converted.pdf`));
check("다른 출처 Origin 의 삭제 요청은 거절(403)",
  (await a.req(`/api/documents/${doc.id}`, { method: "DELETE", headers: { origin: "https://evil.example" } })).status === 403);
check("문서 삭제 204", (await a.req(`/api/documents/${doc.id}`, { method: "DELETE" })).status === 204);
check("삭제 뒤 문서 조회 404", (await a.json(`/api/documents/${doc.id}`)).status === 404);
check("삭제 뒤 파일 내려받기 404", (await a.req(`/api/documents/${doc.id}/file`)).status === 404);
check("삭제 뒤 문서 목록에 없음", !(await a.json("/api/documents")).body.documents.some((d) => d.id === doc.id));
if (q.conversationId) {
  const conv = (await a.json(`/api/conversations/${q.conversationId}`)).body;
  const text = JSON.stringify(conv.messages.map((m) => m.citations));
  check("대화 기록의 출처에 지운 문서 ID·발췌가 남지 않음", !text.includes(doc.id) && (!cited || text.includes('"deleted":true')));
}
if (useDocker) {
  check("DB: documents·chunks 0행", psql(`SELECT (SELECT count(*) FROM documents WHERE id='${doc.id}') + (SELECT count(*) FROM chunks WHERE document_id='${doc.id}')`) === "0");
  check("DB: messages 에 문서 ID 없음", psql(`SELECT count(*) FROM messages WHERE citations::text LIKE '%${doc.id}%'`) === "0");
  check("파일 볼륨: 문서 디렉터리 없음", !fileExists(`${a.userId}/${doc.id}`));
}

// ── 2) 회원 탈퇴 ───────────────────────────────────────────────
const c = new Client(base, null);
const email = `del-acct-${t}@example.com`;
await c.login(email);
const other = new Client(base, null);
await other.login(`del-other-${t}@example.com`);
const otherDoc = (await other.waitReady((await other.upload("회의록_가상.hwp", sample("회의록_가상.hwp"))).body.id)).body.document;

const d1 = (await c.waitReady((await c.upload("취업규칙_한빛데이터_가상.pdf", sample("취업규칙_한빛데이터_가상.pdf"))).body.id)).body.document;
const d2 = (await c.waitReady((await c.upload("2026_예산_가상.xlsx", sample("2026_예산_가상.xlsx"))).body.id)).body.document;
const cq = await c.chat("급여는 매월 며칠에 지급하나요?");
const convFd = new FormData();
convFd.append("file", new Blob([sample("회의록_가상.hwp")]), "회의록_가상.hwp");
convFd.append("target", "pdf");
const conv = (await c.json("/api/conversions", { method: "POST", body: convFd })).body;
for (let i = 0; i < 60; i++) {
  const st = (await c.json(`/api/conversions/${conv.id}`)).body?.conversion?.status;
  if (st === "ready" || st === "failed") break;
  await sleep(1000);
}
const uid = c.userId;

check("확인 문구 없이 탈퇴 요청은 400", (await c.json("/api/account", { method: "DELETE" })).status === 400);
check("다른 출처 Origin 의 탈퇴 요청은 403", (await c.req("/api/account", {
  method: "DELETE", headers: { origin: "https://evil.example", "content-type": "application/json" }, body: JSON.stringify({ confirm: "탈퇴" }),
})).status === 403);
check("거절된 요청 뒤에도 계정은 그대로", (await c.json("/api/documents")).body.documents.length === 2);
const del = await c.req("/api/account", { method: "DELETE", headers: { "content-type": "application/json" }, body: JSON.stringify({ confirm: "탈퇴" }) });
check("탈퇴 204", del.status === 204);
check("탈퇴 뒤 옛 세션으로 문서 목록 401", (await c.json("/api/documents")).status === 401);
check("탈퇴 뒤 옛 세션으로 문서 조회·파일 401", (await c.json(`/api/documents/${d1.id}`)).status === 401 && (await c.req(`/api/documents/${d2.id}/file`)).status === 401);
check("탈퇴 뒤 옛 세션으로 대화 조회 401", !cq.conversationId || (await c.json(`/api/conversations/${cq.conversationId}`)).status === 401);
check("탈퇴 뒤 옛 세션으로 변환 결과 401", (await c.req(`/api/conversions/${conv.id}/file`)).status === 401);
check("탈퇴 뒤 옛 세션으로 질문·업로드 401",
  (await c.chat("아무 질문")).status === 401 && (await c.upload("x.pdf", sample("취업규칙_한빛데이터_가상.pdf"))).status === 401);
const again = new Client(base, null);
await again.login(email);
check("같은 이메일로 다시 가입하면 빈 새 계정", again.userId !== uid && (await again.json("/api/documents")).body.documents.length === 0);
check("다른 사용자의 문서는 그대로", (await other.json(`/api/documents/${otherDoc.id}`)).status === 200);
if (useDocker) {
  const counts = psql(`SELECT (SELECT count(*) FROM users WHERE id='${uid}') + (SELECT count(*) FROM accounts WHERE "userId"='${uid}')
    + (SELECT count(*) FROM documents WHERE user_id='${uid}') + (SELECT count(*) FROM chunks WHERE user_id='${uid}')
    + (SELECT count(*) FROM conversations WHERE user_id='${uid}') + (SELECT count(*) FROM messages WHERE user_id='${uid}')
    + (SELECT count(*) FROM usage_daily WHERE user_id='${uid}') + (SELECT count(*) FROM conversions WHERE user_id='${uid}')`);
  check("DB: users·accounts·documents·chunks·conversations·messages·usage_daily·conversions 0행", counts === "0", `남은 행 ${counts}`);
  check("파일 볼륨: 사용자 디렉터리 없음", !fileExists(uid));
  check("파일 볼륨: 다른 사용자 파일은 그대로", fileExists(`${other.userId}/${otherDoc.id}`));
}

// ── 3) 처리 중에 탈퇴(경쟁 상태) ─────────────────────────────────
const r = new Client(base, null);
await r.login(`del-race-${t}@example.com`);
const ru = await r.upload("용역계약서_가상.docx", sample("용역계약서_가상.docx"));
check("처리 중 탈퇴 204", (await r.req("/api/account", { method: "DELETE", headers: { "content-type": "application/json" }, body: JSON.stringify({ confirm: "탈퇴" }) })).status === 204);
if (useDocker) {
  let gone = false;
  for (let i = 0; i < 30 && !gone; i++) {
    await sleep(1000);
    gone = !fileExists(r.userId) && psql(`SELECT count(*) FROM chunks WHERE document_id='${ru.body.id}'`) === "0";
  }
  check("처리 중 탈퇴: 워커가 만든 변환본·조각까지 남지 않음", gone);
}

for (const x of results) console.log(`${x.ok ? "PASS" : "FAIL"}  ${x.name}${x.detail ? `  (${x.detail})` : ""}`);
const failed = results.filter((x) => !x.ok).length;
console.log(`\n${results.length - failed}/${results.length} 통과${useDocker ? "" : "  (DB·파일 확인은 --docker 로)"}`);
process.exitCode = failed ? 1 : 0;
