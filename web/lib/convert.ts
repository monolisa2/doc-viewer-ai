// 변환할 수 있는 형식 조합. 워커(worker/app/convert_routes.py)와 같은 표를 쓴다.
import type { FileType } from "./filetype";

export type TargetType = "pdf" | "docx" | "hwp" | "hwpx";
export type Route = { target: TargetType; note?: string };

/** note 가 있으면 PDF를 거치는 변환이라 모양은 비슷하지만 편집이 불편할 수 있다는 뜻이다. */
const VIA_PDF = "모양은 원본과 비슷하지만, 글이 상자 단위로 나뉘어 고치기는 불편할 수 있어요.";
export const ROUTES: Record<FileType, Route[]> = {
  docx: [{ target: "pdf" }, { target: "hwpx", note: VIA_PDF }, { target: "hwp", note: VIA_PDF }],
  xlsx: [{ target: "pdf" }],
  pdf: [{ target: "docx", note: VIA_PDF }, { target: "hwpx", note: VIA_PDF }, { target: "hwp", note: VIA_PDF }],
  hwp: [{ target: "pdf" }, { target: "hwpx" }, { target: "docx", note: VIA_PDF }],
  hwpx: [{ target: "pdf" }, { target: "hwp" }, { target: "docx", note: VIA_PDF }],
};

export const TYPE_LABEL: Record<string, string> = {
  pdf: "PDF", docx: "워드(DOCX)", xlsx: "엑셀(XLSX)", hwp: "한글(HWP)", hwpx: "한글(HWPX)",
};

export const canConvert = (from: string, to: string) =>
  (ROUTES as Record<string, Route[]>)[from]?.some((r) => r.target === to) ?? false;

/** 내려받을 파일 이름: 원래 이름에서 확장자만 바꾼다. */
export const resultFilename = (filename: string, target: string) => filename.replace(/\.[^.]+$/, "") + "." + target;

export const MIME: Record<TargetType, string> = {
  pdf: "application/pdf",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  hwp: "application/x-hwp",
  hwpx: "application/hwp+zip",
};
