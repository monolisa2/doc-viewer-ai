// 파일 변환 점검: 샘플 문서로 지원하는 모든 조합을 변환하고, 결과 파일이 진짜 그 형식인지와
// 본문 글자가 살아 있는지(워드·HWPX 결과) 확인한다. 변환은 로그인 없이 쓰므로 A·B는 비회원(쿠키만)이고,
// 다른 비회원·회원의 변환 결과는 404여야 한다.
// 사용: node eval/convert_test.mjs --base http://localhost:3000   (회원 확인에 AUTH_DEV_LOGIN=1 필요)
import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";
import { Client } from "./client.mjs";

const args = Object.fromEntries(process.argv.slice(2).join(" ").split("--").filter(Boolean).map((s) => s.trim().split(/\s+/)));
const base = args.base ?? "http://localhost:3000";
const samples = path.join(import.meta.dirname, "..", "samples");
const A = new Client(base, null), B = new Client(base, null), M = new Client(base, null);
const t = Date.now();
await M.login(`conv-member-${t}@example.com`);

const results = [];
const check = (name, ok, detail = "") => results.push({ name, ok, detail });

// 아주 작은 ZIP 읽기: 이름 → 내용
function unzip(buf) {
  const out = {};
  let eocd = buf.length - 22;
  while (eocd >= 0 && buf.readUInt32LE(eocd) !== 0x06054b50) eocd--;
  if (eocd < 0) return null;
  let p = buf.readUInt32LE(eocd + 16);
  const n = buf.readUInt16LE(eocd + 10);
  for (let i = 0; i < n; i++) {
    const method = buf.readUInt16LE(p + 10), csize = buf.readUInt32LE(p + 20);
    const nlen = buf.readUInt16LE(p + 28), xlen = buf.readUInt16LE(p + 30), clen = buf.readUInt16LE(p + 32);
    const off = buf.readUInt32LE(p + 42);
    const name = buf.subarray(p + 46, p + 46 + nlen).toString();
    const ds = off + 30 + buf.readUInt16LE(off + 26) + buf.readUInt16LE(off + 28);
    const data = buf.subarray(ds, ds + csize);
    try { out[name] = method === 8 ? zlib.inflateRawSync(data) : data; } catch { out[name] = Buffer.alloc(0); }
    p += 46 + nlen + xlen + clen;
  }
  return out;
}
const plain = (xml) => xml.replace(/<[^>]+>/g, "").replace(/\s+/g, "");

function verify(target, buf, phrase) {
  if (target === "pdf") return buf.subarray(0, 5).toString() === "%PDF-" && buf.includes("%%EOF") ? "" : "PDF 형식 아님";
  if (target === "hwp") return buf.readUInt32BE(0) === 0xd0cf11e0 ? "" : "HWP(OLE) 형식 아님";
  const z = unzip(buf);
  if (!z) return "ZIP 형식 아님";
  if (target === "docx") {
    const x = z["word/document.xml"];
    if (!x) return "word/document.xml 없음";
    return plain(x.toString()).includes(phrase) ? "" : `본문에 "${phrase}" 없음`;
  }
  if (target === "hwpx") {
    if (z["mimetype"]?.toString() !== "application/hwp+zip") return "HWPX mimetype 아님";
    const text = Object.entries(z).filter(([k]) => /^Contents\/section\d+\.xml$/.test(k)).map(([, v]) => plain(v.toString())).join("");
    return text.includes(phrase) ? "" : `본문에 "${phrase}" 없음`;
  }
  return "알 수 없는 형식";
}

async function submit(c, name, target, bytes) {
  const fd = new FormData();
  fd.append("file", new Blob([bytes ?? fs.readFileSync(path.join(samples, name))]), name);
  fd.append("target", target);
  return c.json("/api/conversions", { method: "POST", body: fd });
}
async function wait(c, id, ms = 300_000) {
  const t0 = Date.now();
  for (;;) {
    const r = await c.json(`/api/conversions/${id}`);
    if (r.body?.conversion && !["queued", "processing"].includes(r.body.conversion.status)) return r.body.conversion;
    if (Date.now() - t0 > ms) return { status: "timeout" };
    await new Promise((r) => setTimeout(r, 1000));
  }
}

const CASES = [
  ["용역계약서_가상.docx", "pdf"], ["용역계약서_가상.docx", "hwpx", "용역"], ["용역계약서_가상.docx", "hwp"],
  ["2026_예산_가상.xlsx", "pdf"],
  ["취업규칙_한빛데이터_가상.pdf", "docx", "한빛데이터"], ["취업규칙_한빛데이터_가상.pdf", "hwpx", "한빛데이터"], ["취업규칙_한빛데이터_가상.pdf", "hwp"],
  ["회의록_가상.hwp", "pdf"], ["회의록_가상.hwp", "hwpx", "경영회의"], ["회의록_가상.hwp", "docx", "경영회의"],
  ["사업계획서_가상.hwpx", "pdf"], ["사업계획서_가상.hwpx", "hwp"], ["사업계획서_가상.hwpx", "docx", "한빛"],
];
// 모두 먼저 등록하고(대기열) 차례로 결과를 확인한다.
const jobs = [];
for (const [name, target, phrase] of CASES) {
  const r = await submit(A, name, target);
  jobs.push({ name, target, phrase, r });
}
let firstId = null;
for (const j of jobs) {
  const label = `${j.name.split("_")[0]} ${j.name.split(".").pop().toUpperCase()} → ${j.target.toUpperCase()}`;
  if (j.r.status !== 202) { check(label, false, `등록 ${j.r.status} ${j.r.body?.error ?? ""}`); continue; }
  const t0 = Date.now();
  const c = await wait(A, j.r.body.id);
  if (c.status !== "ready") { check(label, false, `${c.status} ${c.error ?? ""}`); continue; }
  const res = await A.req(`/api/conversions/${j.r.body.id}/file`);
  const buf = Buffer.from(await res.arrayBuffer());
  const cd = res.headers.get("content-disposition") ?? "";
  const err = verify(j.target, buf, j.phrase);
  const nameOk = decodeURIComponent(cd).endsWith(`.${j.target}`);
  check(`${label} (${((Date.now() - t0) / 1000).toFixed(1)}초, ${Math.round(buf.length / 1024)}KB)`, !err && nameOk, err || (nameOk ? "" : `파일 이름 ${cd}`));
  firstId ??= j.r.body.id;
}

// 잘못된 요청
check("엑셀 → 워드는 지원 안 함(400)", (await submit(A, "2026_예산_가상.xlsx", "docx")).status === 400);
check("이상한 대상 형식(400)", (await submit(A, "회의록_가상.hwp", "exe")).status === 400);
check("가짜 파일(415)", (await submit(A, "가짜.pdf", "docx", Buffer.from("hello, not a pdf"))).status === 415);

// 비회원·회원 구분
const fresh = new Client(base, null);
const empty = await fresh.json("/api/conversions");
check("처음 온 비회원: 목록 200·빈 목록·한도 표시", empty.status === 200 && empty.body.conversions.length === 0 && empty.body.guest === true && empty.body.usage.remaining > 0);
check("비회원 쿠키 없이 남의 변환 조회 404", firstId ? (await fresh.json(`/api/conversions/${firstId}`)).status === 404 : false);
const mr = await submit(M, "회의록_가상.hwp", "pdf");
const mc = mr.status === 202 ? await wait(M, mr.body.id) : { status: "x" };
check("회원도 변환 가능", mc.status === "ready");
const ml = (await M.json("/api/conversions")).body;
check("회원 목록에는 회원 것만(비회원 A 것 없음)", ml.guest === false && ml.conversions.some((c) => c.id === mr.body.id) && !ml.conversions.some((c) => c.id === firstId));
check("비회원 A는 회원 변환 조회 404", (await A.json(`/api/conversions/${mr.body.id}`)).status === 404);
check("비회원 A는 회원 변환 내려받기 404", (await A.req(`/api/conversions/${mr.body.id}/file`)).status === 404);
check("회원은 비회원 A 변환 조회 404", (await M.json(`/api/conversions/${firstId}`)).status === 404);

// 격리
if (firstId) {
  check("비회원 B가 A의 변환 조회 404", (await B.json(`/api/conversions/${firstId}`)).status === 404);
  check("비회원 B가 A의 변환 결과 내려받기 404", (await B.req(`/api/conversions/${firstId}/file`)).status === 404);
  check("비회원 B가 A의 변환 삭제 404", (await B.req(`/api/conversions/${firstId}`, { method: "DELETE" })).status === 404);
  check("비회원 B 목록에 A 변환 없음", !((await B.json("/api/conversions")).body.conversions ?? []).some((c) => c.id === firstId));
  check("A 변환 삭제 204", (await A.req(`/api/conversions/${firstId}`, { method: "DELETE" })).status === 204);
  check("삭제 뒤 내려받기 404", (await A.req(`/api/conversions/${firstId}/file`)).status === 404);
}

// 뒷정리: 비회원 변환은 지우고, 회원은 탈퇴한다.
for (const c of (await A.json("/api/conversions")).body.conversions) await A.req(`/api/conversions/${c.id}`, { method: "DELETE" });
await M.req("/api/account", { method: "DELETE", headers: { "content-type": "application/json" }, body: JSON.stringify({ confirm: "탈퇴" }) });
for (const r of results) console.log(`${r.ok ? "PASS" : "FAIL"}  ${r.name}${r.ok || !r.detail ? "" : "  — " + r.detail}`);
const failed = results.filter((r) => !r.ok).length;
console.log(`\n${results.length - failed}/${results.length} 통과`);
process.exit(failed ? 1 : 0);
