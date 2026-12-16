// 브라우저에서 쓰는 WASM·워커 파일을 public/vendor 로 복사한다(빌드 전 자동 실행).
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const out = path.resolve(import.meta.dirname, "../public/vendor");
fs.mkdirSync(out, { recursive: true });
const copy = (from, name) => fs.copyFileSync(from, path.join(out, name));
copy(require.resolve("@rhwp/core/rhwp_bg.wasm"), "rhwp_bg.wasm");
const pdfjsDir = path.dirname(require.resolve("pdfjs-dist/package.json"));
copy(path.join(pdfjsDir, "build/pdf.worker.min.mjs"), "pdf.worker.min.mjs");
console.log("vendor files copied");
