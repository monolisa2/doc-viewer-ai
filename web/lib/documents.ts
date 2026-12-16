import { sql } from "./db";
import { notFound } from "./api";

export const DOC_COLUMNS = sql`
  id, filename, file_type AS "fileType", size_bytes::float8 AS "sizeBytes", status, error,
  page_count AS "pageCount", summary, keywords, searchable, ocr_pages AS "ocrPages", (pdf_path IS NOT NULL) AS "hasPdf",
  created_at AS "createdAt"`;

export type DocRow = {
  id: string; filename: string; fileType: string; sizeBytes: number; status: string; error: string | null;
  pageCount: number | null; summary: string | null; keywords: string[] | null; searchable: boolean | null;
  ocrPages: number; hasPdf: boolean; createdAt: string;
};

/** 내 문서 한 건. 다른 사람 문서거나 없으면 404. */
export async function getOwnDocument(userId: string, id: string) {
  const [row] = await sql<DocRow[]>`SELECT ${DOC_COLUMNS} FROM documents WHERE id = ${id} AND user_id = ${userId}`;
  if (!row) throw notFound();
  return row;
}
