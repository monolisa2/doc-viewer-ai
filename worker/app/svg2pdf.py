"""rhwp 가 그린 쪽 SVG(p0.svg, p1.svg …)를 PDF 하나로 묶는다. 변환기 컨테이너에서 하위 프로세스로 실행한다.
사용: python -m app.svg2pdf <SVG 디렉터리> <출력 PDF>
글자는 SVG의 <text> 그대로 PDF 글자로 들어가므로 PDF에서 찾기·복사가 된다(글꼴은 컨테이너의 나눔·Noto CJK)."""
import re
import resource
import sys
from pathlib import Path

import pymupdf


def main(src: str, out: str) -> int:
    resource.setrlimit(resource.RLIMIT_AS, (1536 * 1024 * 1024,) * 2)
    pages = sorted(Path(src).glob("p*.svg"), key=lambda p: int(re.sub(r"\D", "", p.stem) or 0))
    if not pages:
        print("no pages", file=sys.stderr)
        return 2
    pdf = pymupdf.open()
    for p in pages:
        with pymupdf.open(p) as svg:
            with pymupdf.open("pdf", svg.convert_to_pdf()) as one:
                pdf.insert_pdf(one)
    pdf.save(out, garbage=3, deflate=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
