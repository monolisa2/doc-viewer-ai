import Link from "next/link";
export default function NotFound() {
  return (
    <main className="hero">
      <p className="big">404</p>
      <h1>찾을 수 없습니다</h1>
      <p className="muted">주소가 잘못되었거나, 지워졌거나, 볼 수 있는 권한이 없는 문서입니다.</p>
      <Link className="btn btn-primary" href="/docs">내 문서로 가기</Link>
    </main>
  );
}
