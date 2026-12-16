"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";

const LINKS = [
  { href: "/", label: "파일 변환", guest: true },
  { href: "/docs", label: "내 문서", guest: true },
  { href: "/chat", label: "질문", guest: true },
  { href: "/settings", label: "설정", guest: false },
];

/** 머리글 메뉴. 지금 보고 있는 화면의 메뉴를 강조한다. 비회원에게는 설정을 숨긴다
 *  (내 문서·질문을 누르면 로그인 화면으로 간다). */
export default function NavLinks({ loggedIn }: { loggedIn: boolean }) {
  const path = usePathname();
  return (
    <>
      {LINKS.filter((l) => loggedIn || l.guest).map((l) => {
        const active = l.href === "/" ? path === "/" : path === l.href || path.startsWith(l.href + "/");
        return (
          <Link key={l.href} href={l.href} className={active ? "active" : ""} aria-current={active ? "page" : undefined}>
            {l.label}
          </Link>
        );
      })}
    </>
  );
}
