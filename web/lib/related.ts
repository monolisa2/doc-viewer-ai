// 관련 문서 추천: 문서 단위 임베딩(그 문서 조각 임베딩의 평균)의 코사인 유사도.
// 반드시 내 문서끼리만 비교한다(user_id 조건). 처리 중·실패·임베딩 없는 문서는 빠진다.
import { sql } from "./db";

export type Related = { id: string; filename: string; fileType: string; summary: string | null; similarity: number };

export const RELATED_LIMIT = 5;
/** 이보다 덜 닮은 문서는 보여 주지 않는다(코사인 유사도). 샘플 문서에서 주제가 다른 쌍이 0.39~0.50,
 * 관련 있는 쌍(예산↔사업계획서 0.81, 회의록↔사업계획서 0.65)은 그 위였다. */
export const RELATED_MIN_SIMILARITY = 0.5;

export async function relatedDocuments(userId: string, documentId: string, limit = RELATED_LIMIT): Promise<Related[]> {
  const rows = await sql<Related[]>`
    SELECT o.id, o.filename, o.file_type AS "fileType", o.summary,
      (1 - (o.embedding <=> d.embedding))::float8 AS similarity
    FROM documents d
    JOIN documents o ON o.user_id = d.user_id AND o.id <> d.id
    WHERE d.id = ${documentId} AND d.user_id = ${userId} AND o.user_id = ${userId}
      AND d.embedding IS NOT NULL AND o.embedding IS NOT NULL AND o.status = 'ready'
    ORDER BY o.embedding <=> d.embedding
    LIMIT ${limit}`;
  return rows.filter((r) => r.similarity >= RELATED_MIN_SIMILARITY);
}
