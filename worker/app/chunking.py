"""청킹: 문단 경계를 지키며 조각당 약 800자, 앞뒤 100자 겹침. 표는 가능하면 한 조각으로.
조각은 같은 위치(쪽 번호 또는 시트·구역) 안에서만 만든다 → 조각마다 출처 위치가 하나로 정해진다."""
import re
from dataclasses import dataclass

from .extract import Block


@dataclass
class Chunk:
    seq: int
    content: str
    page: int | None
    locator: str | None


TABLE_MAX = 2000  # 이보다 긴 표는 행 단위로 나누고 머리글을 반복한다
CAPTION_MAX = 200  # 표 조각 앞에 붙이는 바로 앞 문단(표 제목·설명)의 최대 길이


def _split_long(text: str, size: int) -> list[str]:
    """문단 하나가 너무 길면 문장 경계(없으면 글자 수)로 자른다."""
    if len(text) <= size:
        return [text]
    sentences = re.split(r"(?<=[.!?。다])\s+", text)
    out, cur = [], ""
    for s in sentences:
        while len(s) > size:
            if cur:
                out.append(cur)
                cur = ""
            out.append(s[:size])
            s = s[size:]
        if len(cur) + len(s) + 1 > size and cur:
            out.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        out.append(cur)
    return out


def _split_table(md: str) -> list[str]:
    lines = md.split("\n")
    if len(md) <= TABLE_MAX or len(lines) <= 3:
        return [md]
    head, rows = lines[:2], lines[2:]
    out, cur = [], []
    for r in rows:
        if cur and len("\n".join(head + cur + [r])) > TABLE_MAX:
            out.append("\n".join(head + cur))
            cur = []
        cur.append(r)
    if cur:
        out.append("\n".join(head + cur))
    return out


def chunk_blocks(blocks: list[Block], size: int = 800, overlap: int = 100) -> list[Chunk]:
    # 같은 위치끼리 묶는다(순서 유지)
    units: list[tuple[tuple, list[Block]]] = []
    for b in blocks:
        key = (b.page, b.locator)
        if units and units[-1][0] == key:
            units[-1][1].append(b)
        else:
            units.append((key, [b]))

    chunks: list[Chunk] = []

    def emit(text: str, page, locator):
        text = text.strip()
        if text:
            chunks.append(Chunk(seq=len(chunks), content=text, page=page, locator=locator))

    for (page, locator), bs in units:
        cur = ""
        last_para = ""
        for b in bs:
            if b.table:
                if cur:
                    emit(cur, page, locator)
                    cur = ""
                # 표만 떼어 두면 "무엇의 표인지"가 사라지므로 바로 앞 문단(표 설명)을 함께 넣는다
                caption = last_para if len(last_para) <= CAPTION_MAX else ""
                for part in _split_table(b.text):
                    emit(f"{caption}\n\n{part}" if caption else part, page, locator)
                continue
            for para in (p.strip() for p in re.split(r"\n\s*\n", b.text)):
                if not para:
                    continue
                last_para = para.split("\n")[-1] if len(para) > CAPTION_MAX else para
                for piece in _split_long(para, size):
                    if cur and len(cur) + len(piece) + 2 > size:
                        emit(cur, page, locator)
                        tail = cur[-overlap:] if overlap else ""
                        # 겹침은 단어 경계에서 시작한다
                        sp = tail.find(" ")
                        tail = tail[sp + 1:] if 0 <= sp < len(tail) - 1 else tail
                        cur = f"{tail}\n\n{piece}" if tail else piece
                    else:
                        cur = f"{cur}\n\n{piece}" if cur else piece
        if cur:
            emit(cur, page, locator)
    return chunks
