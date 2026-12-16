import { redirect } from "next/navigation";
// 예전 주소. 파일 변환은 이제 첫 화면에 있다.
export default function ConvertPage() {
  redirect("/");
}
