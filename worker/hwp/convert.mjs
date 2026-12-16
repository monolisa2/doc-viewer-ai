// rhwp(@rhwp/core)로 한글 문서를 변환한다. 변환기 컨테이너(네트워크 없음)에서만 실행한다.
// 사용: node convert.mjs <op> <입력> <출력>
//   svg       : HWP·HWPX → 쪽마다 <출력>/p{번호}.svg (PDF로 묶는 것은 app.svg2pdf)
//   hwpx | hwp: HWP·HWPX → HWPX 또는 HWP
//   pdf-hwpx | pdf-hwp : PDF → HWPX 또는 HWP (rhwp의 PDF 가져오기)
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
// 서버에는 캔버스가 없으므로 글자 폭을 근사한다(extract.mjs 와 같은 규칙).
globalThis.measureTextWidth = (font, text) => {
  const m = /(\d+(?:\.\d+)?)px/.exec(font);
  const size = m ? Number(m[1]) : 13;
  let w = 0;
  for (const ch of text) w += ch.codePointAt(0) >= 0x1100 ? size : size * 0.55;
  return w;
};
const mod = await import("@rhwp/core");
mod.initSync({ module: fs.readFileSync(require.resolve("@rhwp/core/rhwp_bg.wasm")) });

const [op, input, output] = process.argv.slice(2);
const bytes = new Uint8Array(fs.readFileSync(input));
const fail = (msg) => { process.stderr.write(msg + "\n"); process.exit(2); };

if (op === "pdf-hwpx" || op === "pdf-hwp") {
  if (!mod.HwpDocument.supportsPdfImport()) fail("pdf import unsupported");
  const doc = mod.HwpDocument.importPdf(bytes, {});
  fs.writeFileSync(output, op === "pdf-hwpx" ? doc.exportHwpx() : doc.exportHwp());
} else {
  const doc = new mod.HwpDocument(bytes);
  if (op === "svg") {
    fs.mkdirSync(output, { recursive: true });
    const n = doc.pageCount();
    if (n > 500) fail("too many pages");
    for (let i = 0; i < n; i++) {
      // 스크립트·이벤트 속성은 빼고 쓴다(신뢰할 수 없는 입력).
      const svg = doc.renderPageSvg(i)
        .replace(/<script[\s\S]*?<\/script>/gi, "")
        .replace(/\son[a-z]+\s*=\s*("[^"]*"|'[^']*')/gi, "");
      fs.writeFileSync(path.join(output, `p${i}.svg`), svg);
    }
  } else if (op === "hwpx") fs.writeFileSync(output, doc.exportHwpx());
  else if (op === "hwp") fs.writeFileSync(output, doc.exportHwp());
  else fail("unknown op");
}
