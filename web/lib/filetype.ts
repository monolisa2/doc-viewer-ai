// 확장자가 아니라 파일 앞부분의 시그니처(매직 바이트)와 내부 구조로 형식을 판별한다.
export type FileType = "pdf" | "docx" | "xlsx" | "hwp" | "hwpx";
export type Sniff = { ok: true; type: FileType } | { ok: false; reason: string };

const ENCRYPTED = "암호가 걸린 파일은 올릴 수 없습니다.";
const UNSUPPORTED = "지원하지 않는 형식입니다. PDF, HWP, HWPX, DOCX, XLSX만 올릴 수 있습니다.";

/** 압축을 푼 전체 크기 상한(ZIP 폭탄 방지). 정상적인 50MB 이하 문서는 여기에 한참 못 미친다. */
const MAX_UNZIPPED_BYTES = 1024 * 1024 * 1024;
const TOO_BIG_UNZIPPED = "압축을 풀면 너무 커지는 파일이라 올릴 수 없습니다.";

const startsWith = (b: Uint8Array, sig: number[]) => sig.every((v, i) => b[i] === v);
const ascii = (s: string) => Buffer.from(s, "latin1");

/** ZIP 중앙 디렉터리에서 항목 이름과 암호화 플래그를 읽는다. */
function zipEntries(buf: Buffer): { names: string[]; encrypted: boolean; unzipped: number } | null {
  const min = Math.max(0, buf.length - 65557);
  let eocd = -1;
  for (let i = buf.length - 22; i >= min; i--) {
    if (buf.readUInt32LE(i) === 0x06054b50) { eocd = i; break; }
  }
  if (eocd < 0) return null;
  const count = buf.readUInt16LE(eocd + 10);
  let off = buf.readUInt32LE(eocd + 16);
  const names: string[] = [];
  let encrypted = false;
  let unzipped = 0;
  for (let n = 0; n < count && off + 46 <= buf.length; n++) {
    if (buf.readUInt32LE(off) !== 0x02014b50) return null;
    const flags = buf.readUInt16LE(off + 8);
    if (flags & 0x1) encrypted = true;
    const size = buf.readUInt32LE(off + 24);
    unzipped += size === 0xffffffff ? Number.MAX_SAFE_INTEGER : size; // ZIP64 항목은 크기를 믿지 않는다
    const nameLen = buf.readUInt16LE(off + 28);
    const extraLen = buf.readUInt16LE(off + 30);
    const commentLen = buf.readUInt16LE(off + 32);
    names.push(buf.subarray(off + 46, off + 46 + nameLen).toString("utf8"));
    off += 46 + nameLen + extraLen + commentLen;
  }
  return { names, encrypted, unzipped };
}

export function sniffFile(buf: Buffer): Sniff {
  if (buf.length < 8) return { ok: false, reason: UNSUPPORTED };

  // PDF
  if (startsWith(buf, [0x25, 0x50, 0x44, 0x46, 0x2d])) {
    // 암호화된 PDF는 트레일러(또는 xref 스트림)에 /Encrypt 항목이 있다.
    if (buf.includes(ascii("/Encrypt"))) return { ok: false, reason: ENCRYPTED };
    return { ok: true, type: "pdf" };
  }

  // ZIP 기반: DOCX, XLSX, HWPX
  if (startsWith(buf, [0x50, 0x4b, 0x03, 0x04])) {
    const z = zipEntries(buf);
    if (!z) return { ok: false, reason: "손상된 압축 파일입니다." };
    if (z.encrypted) return { ok: false, reason: ENCRYPTED };
    if (z.unzipped > MAX_UNZIPPED_BYTES) return { ok: false, reason: TOO_BIG_UNZIPPED };
    const has = (n: string) => z.names.includes(n);
    // HWPX: 첫 항목이 mimetype 이고 내용이 application/hwp+zip
    if (has("mimetype") && buf.subarray(30, 38).toString("latin1") === "mimetype") {
      const head = buf.subarray(38, 38 + 64).toString("latin1");
      if (head.startsWith("application/hwp+zip")) {
        if (has("META-INF/manifest.xml") && buf.includes(ascii("encryption-data"))) return { ok: false, reason: ENCRYPTED };
        return { ok: true, type: "hwpx" };
      }
    }
    if (has("[Content_Types].xml") && has("word/document.xml")) return { ok: true, type: "docx" };
    if (has("[Content_Types].xml") && has("xl/workbook.xml")) return { ok: true, type: "xlsx" };
    return { ok: false, reason: UNSUPPORTED };
  }

  // OLE 복합 문서: HWP 5.0 (구형 .doc/.xls 와 암호 걸린 OOXML 도 이 형식이다)
  if (startsWith(buf, [0xd0, 0xcf, 0x11, 0xe0, 0xa1, 0xb1, 0x1a, 0xe1])) {
    const sigAt = buf.indexOf(ascii("HWP Document File"));
    if (sigAt >= 0 && sigAt + 40 <= buf.length) {
      const props = buf.readUInt32LE(sigAt + 36);
      if (props & 0x2) return { ok: false, reason: ENCRYPTED };
      return { ok: true, type: "hwp" };
    }
    if (buf.includes(Buffer.from("EncryptionInfo", "utf16le"))) return { ok: false, reason: ENCRYPTED };
    return { ok: false, reason: UNSUPPORTED };
  }

  return { ok: false, reason: UNSUPPORTED };
}
