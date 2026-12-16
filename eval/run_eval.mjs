// 평가 스크립트: /samples 문서를 올리고 eval/questions.json 의 질문을 /api/chat 에 보내
// 필수 표현 포함 여부와 출처 쪽 일치 여부를 표로 출력한다.
// 실행: node eval/run_eval.mjs [--base http://localhost:3000] [--email eval@example.com]
//  - AUTH_DEV_LOGIN=1 서버: 이메일로 로그인(기본: 실행마다 새 사용자 → 하루 한도에 걸리지 않음)
//  - 운영 서버: SESSION_COOKIE='authjs.session-token=...' 환경 변수로 로그인 세션을 넘긴다
//  - --delay 6000: 질문 사이에 6초 쉰다(무료 등급 Gemini 의 분당 호출 한도용. 환경 변수 EVAL_DELAY_MS 와 같음)
//  - --retries 4: 답변이 오류(LLM 한도·과부하 등)로 끝나면 15초부터 두 배씩(최대 90초) 기다려 다시 묻는다
// 결과는 eval/results/<시각>.json 에도 저장한다. 청킹·검색 개수·프롬프트를 바꿀 때마다 다시 돌려 비교한다.
import fs from "node:fs";
import path from "node:path";
import { Client } from "./client.mjs";

const args = Object.fromEntries(process.argv.slice(2).join(" ").split("--").filter(Boolean).map((s) => s.trim().split(/\s+/)));
const here = import.meta.dirname;
const set = JSON.parse(fs.readFileSync(path.join(here, "questions.json"), "utf8"));
const intArg = (v, d) => (Number.isFinite(Number(v)) && Number(v) >= 0 ? Number(v) : d);
const delayMs = intArg(args.delay?.[0] ?? process.env.EVAL_DELAY_MS, 0);
const retries = intArg(args.retries?.[0] ?? process.env.EVAL_RETRIES, 4);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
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
    const r = await client.waitReady(up.body.id, 600_000); // 요약 LLM 이 한도에 걸려 기다리는 시간까지
    doc = r.body.document;
    console.log(`업로드 ${name}: ${doc.status} (${(r.ms / 1000).toFixed(1)}초)`);
  }
  byName.set(name, doc);
}

const norm = (s) => s.replace(/\s+/g, "").toLowerCase();
const NOT_FOUND = "찾지 못했습니다";
const rows = [];

// 질문 하나를 묻는다. 서버가 오류 이벤트(LLM 429·503 등)나 5xx 로 답하면 기다렸다가 다시 묻는다.
// 하루 질문 한도(429 + 한도 안내)는 기다려도 풀리지 않으므로 다시 묻지 않는다.
let asked = 0;
let failStreak = 0;
let stopped = false;
async function ask(question) {
  const r = await askOnce(question);
  failStreak = r.error ? failStreak + 1 : 0;
  // 연달아 실패하면(LLM 하루 한도 소진 등) 남은 질문을 더 기다리지 않고 멈춘다.
  if (failStreak >= 3 && !stopped) {
    stopped = true;
    console.log("질문 3개가 연달아 실패해 멈춥니다. 서버 로그(LLM 하루 한도·키)를 확인하세요. 남은 문항은 FAIL 로 셉니다.");
  }
  return r;
}
async function askOnce(question) {
  for (let attempt = 0; ; attempt++) {
    if (asked++ && delayMs) await sleep(delayMs);
    const r = await client.chat(question);
    const transient = r.error && (r.status >= 500 || (r.status === 200 && r.error) || (r.status === 429 && !/한도/.test(r.error)));
    if (!transient || attempt >= retries) return r;
    const wait = Math.min(90_000, 15_000 * 2 ** attempt);
    console.log(`  오류(${r.status} ${String(r.error).slice(0, 40)}), ${wait / 1000}초 뒤 다시 묻기 ${attempt + 1}/${retries}`);
    await sleep(wait);
  }
}

// questions(기본 20문항)과 ocr(스캔 PDF 를 OCR 로 읽어야 답할 수 있는 문항)을 같은 방식으로 채점한다.
for (const q of [...set.questions, ...(set.ocr ?? [])]) {
  const r = stopped ? { error: "중단됨" } : await ask(q.question);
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
  const r = stopped ? { error: "중단됨" } : await ask(q.question);
  const ok = !r.error && (r.answer ?? "").includes(NOT_FOUND);
  rows.push({ id: q.id, kind: "not_found", answerOk: ok, sourceOk: ok && !(r.citations ?? []).length, pass: ok, answer: r.answer, citations: [], error: r.error ?? null, question: q.question });
}

const pad = (s, n) => String(s).padEnd(n);
console.log(`\n${pad("ID", 5)}${pad("유형", 12)}${pad("답", 4)}${pad("출처", 5)}${pad("결과", 6)}답변(앞부분) / 출처`);
for (const r of rows) {
  console.log(`${pad(r.id, 5)}${pad(r.kind, 12)}${pad(r.answerOk ? "O" : "X", 4)}${pad(r.sourceOk ? "O" : "X", 5)}${pad(r.pass ? "PASS" : "FAIL", 6)}${(r.error ?? r.answer ?? "").replace(/\s+/g, " ").slice(0, 60)} / ${r.citations.join(", ")}`);
}
const answerable = rows.filter((r) => r.kind !== "not_found" && r.kind !== "ocr");
const ocrRows = rows.filter((r) => r.kind === "ocr");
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
if (ocrRows.length) console.log(`스캔 PDF(OCR) 문항: ${ocrRows.filter((r) => r.pass).length}/${ocrRows.length}` +
  ` (검색 재현율 ${ocrRows.filter((r) => r.retrieved).length}/${ocrRows.length})`);

fs.mkdirSync(path.join(here, "results"), { recursive: true });
const out = path.join(here, "results", `${new Date().toISOString().replace(/[:.]/g, "-")}.json`);
fs.writeFileSync(out, JSON.stringify({ base: client.base, score, nfScore, ocrScore: ocrRows.filter((r) => r.pass).length, rows }, null, 2));
console.log(`결과 저장: ${path.relative(process.cwd(), out)}`);
process.exitCode = score >= 16 && nfScore === nf.length ? 0 : 1;
