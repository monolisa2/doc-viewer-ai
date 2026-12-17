// 전화기용 모아(site/m)를 허브 안에 넣는다: src/site.js 를 만든다. 배포 전에 돈다.
import { readFileSync, readdirSync, writeFileSync } from "node:fs";
const dir = new URL("../site/m/", import.meta.url);
const TYPE = { html: "text/html; charset=utf-8", js: "text/javascript; charset=utf-8", svg: "image/svg+xml", webmanifest: "application/manifest+json", png: "image/png" };
const files = {};
for (const f of readdirSync(dir)) {
  const ext = f.split(".").pop();
  if (TYPE[ext]) files["/" + f] = ext === "png" ? [TYPE[ext], readFileSync(new URL(f, dir)).toString("base64"), 1] : [TYPE[ext], readFileSync(new URL(f, dir), "utf8")];
}
writeFileSync(new URL("src/site.js", import.meta.url), "// 만들어진 파일: build.mjs 가 site/m 에서 만든다. 고치지 마세요.\nexport default " + JSON.stringify(files) + ";\n");
console.log("site:", Object.keys(files).join(" "));
