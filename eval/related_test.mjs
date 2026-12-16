// 관련 문서 추천 테스트: 추천 품질(샘플 문서의 주제 관계)과 사용자 격리.
// 실행: node eval/related_test.mjs [--base http://localhost:3000] [--email a@example.com]
//  - AUTH_DEV_LOGIN=1 서버. 사용자 A 에 샘플 문서와 '취업규칙 사본'을, 사용자 B 에 문서 하나를 올린다.
//  - 이미 같은 이름의 ready 문서가 있으면 다시 올리지 않는다(--email 로 같은 계정을 쓰면 LLM 요약 호출을 아낀다).
import fs from "node:fs";
import path from "node:path";
import { Client } from "./client.mjs";

const args = Object.fromEntries(process.argv.slice(2).join(" ").split("--").filter(Boolean).map((s) => s.trim().split(/\s+/)));
const here = import.meta.dirname;
const samples = path.join(here, "..", "samples");
const COPY = "취업규칙_사본_가상.pdf";

let pass = 0, fail = 0;
const check = (name, ok, detail = "") => {
  ok ? pass++ : fail++;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  (${detail})` : ""}`);
};

async function ensure(client, names) {
  const existing = (await client.json("/api/documents")).body.documents;
  const out = new Map();
  for (const [name, file] of names) {
    let doc = existing.find((d) => d.filename === name && d.status === "ready");
    if (!doc) {
      const up = await client.upload(name, fs.readFileSync(path.join(samples, file)));
      if (up.status !== 202) throw new Error(`upload ${name}: ${up.status}`);
      doc = (await client.waitReady(up.body.id, 600_000)).body.document;
      console.log(`업로드 ${name}: ${doc.status}`);
    }
    out.set(name, doc);
  }
  return out;
}

const a = new Client(args.base);
await a.login(args.email || `related-a-${Date.now()}@example.com`);
const docsA = await ensure(a, [
  ["취업규칙_한빛데이터_가상.pdf", "취업규칙_한빛데이터_가상.pdf"],
  ["용역계약서_가상.docx", "용역계약서_가상.docx"],
  ["2026_예산_가상.xlsx", "2026_예산_가상.xlsx"],
  ["사업계획서_가상.hwpx", "사업계획서_가상.hwpx"],
  ["회의록_가상.hwp", "회의록_가상.hwp"],
  ["스캔본_가상.pdf", "스캔본_가상.pdf"],
  [COPY, "취업규칙_한빛데이터_가상.pdf"],
]);
const b = new Client(args.base);
await b.login(`related-b-${Date.now()}@example.com`);
const docsB = await ensure(b, [["회의록_가상.hwp", "회의록_가상.hwp"]]);

const related = async (client, doc) => client.json(`/api/documents/${doc.id}/related`);
const names = (r) => (r.body.related ?? []).map((x) => x.filename);
const idsA = new Set([...docsA.values()].map((d) => d.id));

// 1) 품질
const rules = await related(a, docsA.get("취업규칙_한빛데이터_가상.pdf"));
check("같은 내용의 사본이 1위, 유사도 0.99 이상", names(rules)[0] === COPY && rules.body.related[0].similarity >= 0.99,
  `${names(rules)[0]} ${rules.body.related[0]?.similarity}`);
const budget = await related(a, docsA.get("2026_예산_가상.xlsx"));
check("예산 → 1위 사업계획서", names(budget)[0] === "사업계획서_가상.hwpx", names(budget).join(", "));
check("예산 → 주제가 다른 취업규칙은 추천하지 않음", !names(budget).includes("취업규칙_한빛데이터_가상.pdf"), names(budget).join(", "));
const plan = await related(a, docsA.get("사업계획서_가상.hwpx"));
check("사업계획서 → 1위 예산", names(plan)[0] === "2026_예산_가상.xlsx", names(plan).join(", "));
const minutes = await related(a, docsA.get("회의록_가상.hwp"));
check("회의록(신규 사업 채용·예산 재편성) → 상위 2개가 예산·사업계획서",
  new Set(names(minutes).slice(0, 2)).size === 2 && names(minutes).slice(0, 2).every((n) => ["2026_예산_가상.xlsx", "사업계획서_가상.hwpx"].includes(n)),
  names(minutes).join(", "));
check("유사도 내림차순·자기 자신 제외·최대 5개",
  [rules, budget, plan, minutes].every((r, i) => {
    const l = r.body.related, self = [docsA.get("취업규칙_한빛데이터_가상.pdf"), docsA.get("2026_예산_가상.xlsx"), docsA.get("사업계획서_가상.hwpx"), docsA.get("회의록_가상.hwp")][i];
    return l.length <= 5 && l.every((x, j) => x.id !== self.id && (j === 0 || l[j - 1].similarity >= x.similarity));
  }));

// 2) 스캔 문서(검색 불가면 임베딩 없음): 추천 목록이 비고, 다른 문서의 추천에도 나오지 않는다.
const scan = docsA.get("스캔본_가상.pdf");
if (scan.searchable === false) {
  const r = await related(a, scan);
  check("검색 불가 문서 → 빈 목록", r.status === 200 && r.body.related.length === 0);
  check("검색 불가 문서는 다른 문서의 추천에 안 나옴", ![rules, budget, plan, minutes].some((x) => names(x).includes("스캔본_가상.pdf")));
}

// 3) 격리
const rb = await related(b, docsB.get("회의록_가상.hwp"));
check("B 의 추천에 A 의 문서가 없음(B 는 문서 1개 → 빈 목록)", rb.status === 200 && rb.body.related.every((x) => !idsA.has(x.id)) && rb.body.related.length === 0);
check("A 의 추천에 B 의 문서가 없음", [rules, budget, plan, minutes].every((r) => r.body.related.every((x) => idsA.has(x.id))));
check("남의 문서 추천 요청 → 404", (await related(b, docsA.get("사업계획서_가상.hwpx"))).status === 404);
check("없는 ID → 404", (await a.json("/api/documents/00000000-0000-0000-0000-000000000000/related")).status === 404);
check("로그인 없이 → 401", (await new Client(args.base).json(`/api/documents/${docsA.get("사업계획서_가상.hwpx").id}/related`)).status === 401);

console.log(`\n${pass}/${pass + fail} 통과`);
process.exitCode = fail ? 1 : 0;
