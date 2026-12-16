// 검색 순위 평가(LLM 호출 없음 → 무료 한도를 쓰지 않는다). 재정렬(리랭킹)을 켠 것과 끈 것을 같은 질문으로 비교한다.
// 실행: node eval/retrieval_eval.mjs [--base http://localhost:3000] [--email eval@example.com]
//  - AUTH_DEV_LOGIN=1 서버의 /api/dev/search 를 쓴다(운영 설정에서는 404).
//  - 질문: eval/questions.json 의 questions(+ ocr 가 있으면 함께)와 eval/retrieval_questions.json(바꿔 말한 질문)
//  - 지표: 정답 위치(문서+쪽)가 상위 1·3·5·8개 안에 드는 비율(여러 곳이 정답이면 모두 들어야 함), MRR(첫 정답 순위의 역수 평균)
import fs from "node:fs";
import path from "node:path";
import { Client } from "./client.mjs";

const args = Object.fromEntries(process.argv.slice(2).join(" ").split("--").filter(Boolean).map((s) => s.trim().split(/\s+/)));
const here = import.meta.dirname;
const main = JSON.parse(fs.readFileSync(path.join(here, "questions.json"), "utf8"));
const hard = JSON.parse(fs.readFileSync(path.join(here, "retrieval_questions.json"), "utf8"));
const client = new Client(args.base);
await client.login(args.email || `retrieval-${Date.now()}@example.com`);

const existing = (await client.json("/api/documents")).body.documents;
for (const name of main.documents) {
  if (existing.some((d) => d.filename === name && d.status === "ready")) continue;
  const up = await client.upload(name, fs.readFileSync(path.join(here, "..", "samples", name)));
  if (up.status !== 202) throw new Error(`upload ${name}: ${up.status} ${JSON.stringify(up.body)}`);
  const r = await client.waitReady(up.body.id, 600_000);
  console.log(`업로드 ${name}: ${r.body.document.status}`);
}

const sets = [
  { name: "기본 문항", qs: [...main.questions, ...(main.ocr ?? [])] },
  { name: "바꿔 말한 문항", qs: hard.questions },
];
const KS = [1, 3, 5, 8];
const hit = (res, s) => res.findIndex((x) => x.filename === s.document && x.page === s.page);

async function run(qs, rerank) {
  const per = [];
  let ms = 0;
  for (const q of qs) {
    const r = await client.json("/api/dev/search", {
      method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ question: q.question, rerank, k: 8 }),
    });
    if (r.status !== 200) throw new Error(`/api/dev/search ${r.status}: ${JSON.stringify(r.body)} (AUTH_DEV_LOGIN=1 인가요?)`);
    ms += r.body.ms;
    const ranks = q.sources.map((s) => hit(r.body.results, s)); // -1 = 상위 8개 밖
    const worst = ranks.some((x) => x < 0) ? Infinity : Math.max(...ranks) + 1; // 모든 정답 위치가 들어온 순위
    const first = ranks.filter((x) => x >= 0).length ? Math.min(...ranks.filter((x) => x >= 0)) + 1 : Infinity;
    per.push({ id: q.id, worst, first });
  }
  const recall = Object.fromEntries(KS.map((k) => [k, per.filter((p) => p.worst <= k).length]));
  const mrr = per.reduce((a, p) => a + (Number.isFinite(p.first) ? 1 / p.first : 0), 0) / per.length;
  return { per, recall, mrr, avgMs: Math.round(ms / qs.length) };
}

const report = {};
for (const set of sets) {
  const off = await run(set.qs, false);
  const on = await run(set.qs, true);
  report[set.name] = { n: set.qs.length, off, on };
  console.log(`\n[${set.name}] ${set.qs.length}문항`);
  console.log(`${"".padEnd(10)}${KS.map((k) => `@${k}`.padEnd(8)).join("")}MRR     평균 검색시간`);
  for (const [label, r] of [["재정렬 끔", off], ["재정렬 켬", on]]) {
    console.log(`${label.padEnd(9)} ${KS.map((k) => `${r.recall[k]}/${set.qs.length}`.padEnd(8)).join("")}${r.mrr.toFixed(3).padEnd(8)}${r.avgMs}ms`);
  }
  const changed = off.per.map((p, i) => [p, on.per[i]]).filter(([a, b]) => a.worst !== b.worst);
  if (changed.length) console.log(`순위가 바뀐 문항: ${changed.map(([a, b]) => `${a.id} ${fmt(a.worst)}→${fmt(b.worst)}`).join(", ")}`);
}
function fmt(r) { return Number.isFinite(r) ? `${r}위` : "밖"; }

fs.mkdirSync(path.join(here, "results"), { recursive: true });
const out = path.join(here, "results", `retrieval-${new Date().toISOString().replace(/[:.]/g, "-")}.json`);
fs.writeFileSync(out, JSON.stringify(report, null, 2));
console.log(`\n결과 저장: ${path.relative(process.cwd(), out)}`);
