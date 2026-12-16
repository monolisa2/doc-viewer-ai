import ConvertClient from "./convert/ConvertClient";

// 첫 화면은 파일 변환이다. 로그인 없이 바로 쓸 수 있다.
export default async function Home({ searchParams }: { searchParams: Promise<{ deleted?: string }> }) {
  const { deleted } = await searchParams;
  return (
    <>
      {deleted === "1" && (
        <div className="container">
          <p className="card notice" role="status" data-testid="deleted-notice">
            탈퇴가 끝났습니다. 계정과 문서·대화 기록을 모두 지웠습니다.
          </p>
        </div>
      )}
      <ConvertClient />
    </>
  );
}
