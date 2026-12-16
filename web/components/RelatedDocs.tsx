"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import styles from "./RelatedDocs.module.css";

type Related = { id: string; filename: string; fileType: string; summary: string | null; similarity: number };

/** 문서 보기 옆에 붙는 '관련 문서'. 내용(조각 임베딩 평균)이 비슷한 내 문서를 최대 5개 보여 준다. */
export default function RelatedDocs({ documentId }: { documentId: string }) {
  const [items, setItems] = useState<Related[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let alive = true;
    fetch(`/api/documents/${documentId}/related`)
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then((b) => alive && setItems(b.related))
      .catch(() => alive && setFailed(true));
    return () => { alive = false; };
  }, [documentId]);

  if (failed) return null; // 추천은 부가 기능이라 실패해도 화면을 어지럽히지 않는다
  return (
    <div className="card" data-testid="related-docs">
      <h3 style={{ fontSize: 15, marginTop: 0 }}>관련 문서</h3>
      {items === null ? <p className="muted">찾는 중…</p> : items.length === 0 ? (
        <p className="muted" data-testid="related-empty">내용이 비슷한 다른 문서가 아직 없습니다.</p>
      ) : (
        <ul className={styles.list}>
          {items.map((r) => (
            <li key={r.id} data-testid="related-item">
              <span className={`badge type-${r.fileType}`}>{r.fileType.toUpperCase()}</span>{" "}
              <Link href={`/docs/${r.id}`}>{r.filename}</Link>
              {r.summary && <div className={`muted ${styles.summary}`}>{r.summary}</div>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
