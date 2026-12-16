export const metadata = { title: "이용약관" };

// 초안이다. 공개 전에 법률 전문가 검토를 받아 내용을 확정한다(README 참고).
export default function Terms() {
  return (
    <main className="container" style={{ maxWidth: 760 }}>
      <h1>이용약관 (초안)</h1>
      <p>이 서비스의 AI 답변과 요약은 틀릴 수 있으며, 중요한 판단에는 반드시 원문(출처)을 확인해야 합니다.</p>
      <p>사용자는 자신이 올릴 권리가 있는 문서만 올려야 합니다. 하루 질문 30회, 업로드 20건의 한도가 있습니다.</p>
    </main>
  );
}
