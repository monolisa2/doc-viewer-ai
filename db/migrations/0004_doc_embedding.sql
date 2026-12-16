-- 0004_doc_embedding: 관련 문서 추천용 문서 단위 임베딩 = 그 문서 조각 임베딩의 평균.
-- (요약 임베딩보다 샘플 문서에서 주제 구분이 뚜렷했다. README '관련 문서 추천' 참고)
-- 워커가 문서를 처리할 때 채우고, 이미 처리된 문서는 여기서 한 번에 채운다.
ALTER TABLE documents ADD COLUMN IF NOT EXISTS embedding vector({{EMBEDDING_DIM}});
UPDATE documents d SET embedding = s.e
FROM (SELECT document_id, avg(embedding) AS e FROM chunks WHERE embedding IS NOT NULL GROUP BY document_id) s
WHERE s.document_id = d.id AND d.embedding IS NULL;
