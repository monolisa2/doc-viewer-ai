"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";

const LINKS = [
  { href: "/convert", label: "파일 변환" },
  { href: "/docs", label: "내 문서" },
  { href: "/chat", label: "질문" },
  { href: "/settings", label: "설정" },
];

/** 머리글 메뉴. 지금 보고 있는 화면의 메뉴를 강조한다. */
export default function NavLinks() {
  const path = usePathname();
  return (
    <>
      {LINKS.map((l) => {
        const active = path === l.href || path.startsWith(l.href + "/");
        return (
          <Link key={l.href} href={l.href} className={active ? "active" : ""} aria-current={active ? "page" : undefined}>
            {l.label}
          </Link>
        );
      })}
    </>
  );
}
