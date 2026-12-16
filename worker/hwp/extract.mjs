// rhwp(@rhwp/core)로 HWP·HWPX의 본문과 표를 문단 단위로 뽑아 JSON으로 출력한다.
// 출력: { pageCount, sectionCount, blocks: [{ section, page, text, table }] }  (page 는 1부터)
import fs from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);

// rhwp 는 줄바꿈 계산에 글자 폭 측정 함수가 필요하다. 서버에는 캔버스가 없으므로 근사값을 쓴다
// (한글·한자 등은 글자 크기만큼, 그 밖에는 0.55배). 쪽 번호가 원본과 약간 다를 수 있다.
globalThis.measureTextWidth = (font, text) => {
  const m = /(\d+(?:\.\d+)?)px/.exec(font);
  const size = m ? Number(m[1]) : 13;
  let w = 0;
  for (const ch of text) w += ch.codePointAt(0) >= 0x1100 ? size : size * 0.55;
  return w;
};

const mod = await import("@rhwp/core");
mod.initSync({ module: fs.readFileSync(require.resolve("@rhwp/core/rhwp_bg.wasm")) });

const doc = new mod.HwpDocument(new Uint8Array(fs.readFileSync(process.argv[2])));
const safe = (f, d) => { try { return f(); } catch { return d; } };
const clean = (s) => s.replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, "").trim();

function cellText(sec, para, ctrl, cell) {
  const n = safe(() => doc.getCellParagraphCount(sec, para, ctrl, cell), 0);
  const parts = [];
  for (let q = 0; q < n; q++) {
    const len = safe(() => doc.getCellParagraphLength(sec, para, ctrl, cell, q), 0);
    parts.push(safe(() => doc.getTextInCell(sec, para, ctrl, cell, q, 0, len), ""));
  }
  return clean(parts.join(" ")).replace(/\|/g, "\\|").replace(/\s+/g, " ");
}

function tableMarkdown(sec, para, ctrl) {
  const dim = safe(() => JSON.parse(doc.getTableDimensions(sec, para, ctrl)), null);
  if (!dim || !dim.cellCount) return null;
  const cells = [];
  for (let k = 0; k < dim.cellCount; k++) cells.push(cellText(sec, para, ctrl, k));
  const cols = dim.cellCount === dim.rowCount * dim.colCount ? dim.colCount : 1; // 병합 셀이 있으면 한 줄씩
  const rows = [];
  for (let i = 0; i < cells.length; i += cols) rows.push(cells.slice(i, i + cols));
  if (!rows.some((r) => r.some(Boolean))) return null;
  const line = (r) => `| ${r.join(" | ")} |`;
  return [line(rows[0]), line(rows[0].map(() => "---")), ...rows.slice(1).map(line)].join("\n");
}

const blocks = [];
const sections = doc.getSectionCount();
for (let s = 0; s < sections; s++) {
  const paras = doc.getParagraphCount(s);
  for (let p = 0; p < paras; p++) {
    const page = safe(() => JSON.parse(doc.getPageOfPosition(s, p)).page + 1, null);
    const len = safe(() => doc.getParagraphLength(s, p), 0);
    const text = clean(safe(() => doc.getTextRange(s, p, 0, len), ""));
    if (text) blocks.push({ section: s + 1, page, text, table: false });
    const nctrl = safe(() => JSON.parse(doc.getControlTextPositions(s, p)).length, 0);
    for (let c = 0; c < nctrl; c++) {
      const md = tableMarkdown(s, p, c);
      if (md) blocks.push({ section: s + 1, page, text: md, table: true });
    }
  }
}
process.stdout.write(JSON.stringify({ pageCount: doc.pageCount(), sectionCount: sections, blocks }));
