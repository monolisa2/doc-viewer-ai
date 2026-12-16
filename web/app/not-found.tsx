import Link from "next/link";
export default function NotFound() {
  return (
    <main className="hero">
      <h1>찾을 수 없습니다</h1>
      <p className="muted">문서가 없거나 접근 권한이 없습니다.</p>
      <Link href="/docs">내 문서로</Link>
    </main>
  );
}
