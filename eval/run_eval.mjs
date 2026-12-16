// 평가 스크립트: /samples 문서를 올리고 eval/questions.json 의 질문을 /api/chat 에 보내
// 필수 표현 포함 여부와 출처 쪽 일치 여부를 표로 출력한다.
// 실행: node eval/run_eval.mjs [--base http://localhost:3000] [--email eval@example.com]
//  - AUTH_DEV_LOGIN=1 서버: 이메일로 로그인(기본: 실행마다 새 사용자 → 하루 한도에 걸리지 않음)
//  - 운영 서버: SESSION_COOKIE='authjs.session-token=...' 환경 변수로 로그인 세션을 넘긴다
// 결과는 eval/results/<시각>.json 에도 저장한다. 청킹·검색 개수·프롬프트를 바꿀 때마다 다시 돌려 비교한다.
import fs from "node:fs";
import path from "node:path";
import { Client } from "./client.mjs";

const args = Object.fromEntries(process.argv.slice(2).join(" ").split("--").filter(Boolean).map((s) => s.trim().split(/\s+/)));
const here = import.meta.dirname;
const set = JSON.parse(fs.readFileSync(path.join(here, "questions.json"), "utf8"));
const client = new Client(args.base);
await client.login(args.email || `eval-${Date.now()}@example.com`);

// 1) 문서 준비(이미 같은 이름의 ready 문서가 있으면 그대로 쓴다)
const existing = (await client.json("/api/documents")).body.documents;
const byName = new Map();
for (const name of set.documents) {
  let doc = existing.find((d) => d.filename === name && d.status === "ready");
  if (!doc) {
    const up = await client.upload(name, fs.readFileSync(path.join(here, "..", "samples", name)));
    if (up.status !== 202) throw new Error(`upload ${name}: ${up.status} ${JSON.stringify(up.body)}`);
    const r = await client.waitReady(up.body.id);
    doc = r.body.document;
    console.log(`업로드 ${name}: ${doc.status} (${(r.ms / 1000).toFixed(1)}초)`);
  }
  byName.set(name, doc);
}

const norm = (s) => s.replace(/\s+/g, "").toLowerCase();
const NOT_FOUND = "찾지 못했습니다";
const rows = [];

for (const q of set.questions) {
  const r = await client.chat(q.question);
  const answer = r.error ? "" : r.answer ?? "";
  const missing = q.must_include.filter((m) => !norm(answer).includes(norm(m)));
  const sourceOk = q.sources.every((s) =>
    (r.citations ?? []).some((c) => c.documentId === byName.get(s.document)?.id && c.page === s.page));
  const retrieved = r.retrieved ? q.sources.every((s) => r.retrieved.some((x) => x.filename === s.document && x.page === s.page)) : null;
  // 근거 포함: 정답에 들어가야 할 표현이 LLM에 넘긴 발췌문 안에 모두 있는가(있으면 LLM이 답할 수 있는 상태)
  const ctx = r.retrieved ? norm(r.retrieved.map((x) => x.content ?? "").join("\n")) : null;
  const grounded = ctx == null ? null : q.must_include.every((m) => ctx.includes(norm(m)));
  rows.push({ id: q.id, kind: (q.tags ?? []).join(",") || "-", retrieved, grounded, answerOk: !missing.length, sourceOk, pass: !missing.length && sourceOk,
    answer, citations: (r.citations ?? []).map((c) => `${c.filename}:${c.page ?? c.locator}`), error: r.error ?? null, question: q.question });
}
for (const q of set.not_found) {
  const r = await client.chat(q.question);
  const ok = !r.error && (r.answer ?? "").includes(NOT_FOUND);
  rows.push({ id: q.id, kind: "not_found", answerOk: ok, sourceOk: ok && !(r.citations ?? []).length, pass: ok, answer: r.answer, citations: [], error: r.error ?? null, question: q.question });
}

const pad = (s, n) => String(s).padEnd(n);
console.log(`\n${pad("ID", 5)}${pad("유형", 12)}${pad("답", 4)}${pad("출처", 5)}${pad("결과", 6)}답변(앞부분) / 출처`);
for (const r of rows) {
  console.log(`${pad(r.id, 5)}${pad(r.kind, 12)}${pad(r.answerOk ? "O" : "X", 4)}${pad(r.sourceOk ? "O" : "X", 5)}${pad(r.pass ? "PASS" : "FAIL", 6)}${(r.error ?? r.answer ?? "").replace(/\s+/g, " ").slice(0, 60)} / ${r.citations.join(", ")}`);
}
const answerable = rows.filter((r) => r.kind !== "not_found");
const nf = rows.filter((r) => r.kind === "not_found");
const score = answerable.filter((r) => r.pass).length;
const nfScore = nf.filter((r) => r.pass).length;
const withRet = answerable.filter((r) => r.retrieved !== null);
if (withRet.length) console.log(`\n검색 재현율(정답 위치가 상위 8개 발췌에 포함, LLM과 무관): ${withRet.filter((r) => r.retrieved).length}/${withRet.length}` +
  ` 누락: ${withRet.filter((r) => !r.retrieved).map((r) => r.id).join(", ") || "없음"}`);
const withCtx = answerable.filter((r) => r.grounded !== null);
if (withCtx.length) console.log(`근거 포함(필수 표현이 모두 발췌문 안에 있음, LLM과 무관): ${withCtx.filter((r) => r.grounded).length}/${withCtx.length}` +
  ` 누락: ${withCtx.filter((r) => !r.grounded).map((r) => r.id).join(", ") || "없음"}`);
console.log(`\n정답+출처 일치: ${score}/${answerable.length} (기준 16 이상) ${score >= 16 ? "통과" : "미달"}`);
console.log(`"찾지 못했습니다": ${nfScore}/${nf.length} (기준 ${nf.length}) ${nfScore === nf.length ? "통과" : "미달"}`);

fs.mkdirSync(path.join(here, "results"), { recursive: true });
const out = path.join(here, "results", `${new Date().toISOString().replace(/[:.]/g, "-")}.json`);
fs.writeFileSync(out, JSON.stringify({ base: client.base, score, nfScore, rows }, null, 2));
console.log(`결과 저장: ${path.relative(process.cwd(), out)}`);
process.exitCode = score >= 16 && nfScore === nf.length ? 0 : 1;
