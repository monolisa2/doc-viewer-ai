"""/samples 의 테스트 문서를 만든다. 모든 내용은 가상이며 개인정보가 없다.
필요: python-docx, openpyxl, pymupdf, pillow, LibreOffice(soffice), Node.js(rhwp 로 HWP 생성)
실행: python make_samples.py  (samples/ 에 파일을 쓴다)"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import docx
import openpyxl
import pymupdf
from docx.enum.text import WD_BREAK
from PIL import Image, ImageDraw, ImageFont

from make_hwpx import write_hwpx

OUT = Path(__file__).resolve().parent.parent
FILLER = "이 조항은 가상의 회사 한빛데이터의 사내 규정 예시이며 실제 회사와 관련이 없습니다. "

# ------------------------------------------------------------------ 1. 20쪽 PDF (워드로 만든 뒤 LibreOffice 로 변환)
PAGES = [
    ("한빛데이터 취업규칙", ["가상회사 한빛데이터 취업규칙 2026년 개정판입니다.", "이 규칙은 2026년 3월 1일부터 시행합니다."], None),
    ("제1장 총칙", ["제1조(목적) 이 규칙은 한빛데이터 직원의 근로조건과 복무규율을 정함을 목적으로 합니다.", "제2조(적용범위) 이 규칙은 정규직과 계약직 직원 모두에게 적용합니다."], None),
    ("제2장 근무시간", ["제5조(근무시간) 근무시간은 09:00부터 18:00까지이며 점심시간은 12:00부터 13:00까지입니다.", "1주 근로시간은 휴게시간을 제외하고 40시간으로 합니다."], None),
    ("제3장 유연근무", ["제7조(유연근무) 직원은 출퇴근 시각을 스스로 정할 수 있으나 코어타임 10:00부터 16:00까지는 반드시 근무해야 합니다.", "유연근무 신청은 팀장 승인을 받아야 합니다."], None),
    ("제4장 연차휴가", ["제10조(연차휴가) 근속연수에 따른 연차휴가 일수는 아래 표와 같습니다."],
     [["근속연수", "연차휴가 일수"], ["1년", "15일"], ["3년", "16일"], ["5년", "17일"], ["10년", "19일"], ["21년 이상", "25일"]]),
    ("제5장 경조휴가", ["제12조(경조휴가) 경조사에 따른 휴가 일수는 다음과 같습니다."],
     [["경조사", "휴가 일수"], ["본인 결혼", "5일"], ["자녀 결혼", "1일"], ["배우자 출산", "10일"], ["부모 사망", "5일"]]),
    ("제6장 병가", ["제14조(병가) 업무 외 질병으로 인한 병가는 연 60일 이내로 부여합니다.", "연속 3일 이상 병가를 쓰는 경우 진단서를 제출해야 합니다."], None),
    ("제7장 급여", ["제16조(급여 지급일) 급여는 매월 25일에 지급합니다.", "지급일이 휴일이면 그 전 영업일에 지급합니다."], None),
    ("제8장 상여금", ["제18조(상여금) 상여금은 연 2회 6월과 12월에 지급하며 각각 기본급의 100%로 합니다."], None),
    ("제9장 국내 출장", ["제20조(국내 출장 일비) 국내 출장 시 일비는 1일 30,000원을 지급합니다.", "출장은 사전에 전자결재로 승인을 받아야 합니다."], None),
    ("제10장 출장 숙박비", ["제21조(숙박비 기준) 출장 숙박비 상한은 지역별로 아래와 같습니다."],
     [["지역", "1박 상한"], ["서울", "100,000원"], ["광역시", "80,000원"], ["그 밖의 지역", "70,000원"]]),
    ("제11장 교육 지원", ["제23조(교육비 지원) 직무 관련 교육비는 1인당 연 1,200,000원 한도로 지원합니다.", "교육 신청 전에 팀장의 사전 승인을 받아야 합니다."], None),
    ("제12장 건강검진", ["제25조(건강검진) 회사는 직원에게 매년 종합건강검진을 지원하며, 배우자는 2년에 한 번 지원합니다."], None),
    ("제13장 경조금", ["제27조(경조금) 경조사에 따른 경조금은 아래 표와 같습니다."],
     [["경조사", "경조금"], ["본인 결혼", "500,000원"], ["자녀 결혼", "300,000원"], ["부모 사망", "1,000,000원"]]),
    ("제14장 재택근무", ["제29조(재택근무) 직원은 주 2회까지 재택근무를 할 수 있습니다.", "재택근무는 전주 금요일까지 신청해야 합니다."], None),
    ("제15장 정보보안", ["제31조(정보보안) 회사 노트북을 사외로 반출할 때는 보안담당자의 승인을 받아야 합니다.", "업무 시스템 비밀번호는 90일마다 변경해야 합니다."], None),
    ("제16장 징계", ["제33조(징계의 종류) 징계는 견책, 감봉, 정직, 해고의 네 가지로 합니다.", "징계는 인사위원회의 의결을 거쳐 결정합니다."], None),
    ("제17장 퇴직", ["제35조(사직) 퇴직을 원하는 직원은 퇴직 예정일 30일 전까지 사직서를 제출해야 합니다."], None),
    ("제18장 퇴직금", ["제37조(퇴직금) 1년 이상 계속 근로한 직원에게는 계속근로기간 1년에 대하여 30일분 이상의 평균임금을 퇴직금으로 지급합니다."], None),
    ("부칙", ["제1조(시행일) 이 규칙은 2026년 3월 1일부터 시행합니다.", "제2조(개정 이력) 2024년 1월 1일 제정, 2026년 3월 1일 개정."], None),
]


def soffice_pdf(src: Path, outdir: Path) -> Path:
    with tempfile.TemporaryDirectory() as prof:
        subprocess.run(["soffice", f"-env:UserInstallation=file://{prof}", "--headless", "--convert-to", "pdf",
                        "--outdir", str(outdir), str(src)], check=True, capture_output=True, timeout=180)
    return outdir / (src.stem + ".pdf")


def korean_doc():
    """기본 글꼴을 나눔고딕으로 둔다(LibreOffice 변환 시 한글 띄어쓰기가 PDF에 제대로 남도록)."""
    from docx.oxml.ns import qn
    d = docx.Document()
    for name in ("Normal", "Heading 1", "Heading 2", "Title"):
        st = d.styles[name]
        st.font.name = "NanumGothic"
        st.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "NanumGothic")
    return d


def add_table(d, rows):
    t = d.add_table(rows=len(rows), cols=len(rows[0]))
    t.style = "Table Grid"
    for i, r in enumerate(rows):
        for j, v in enumerate(r):
            t.cell(i, j).text = v


def make_rules_pdf():
    d = korean_doc()
    for i, (title, paras, table) in enumerate(PAGES):
        d.add_heading(title, level=1)
        for p in paras:
            d.add_paragraph(p)
        if table:
            add_table(d, table)
        d.add_paragraph(FILLER)
        if i < len(PAGES) - 1:
            d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "rules.docx"
        d.save(src)
        pdf = soffice_pdf(src, Path(tmp))
        (OUT / "취업규칙_한빛데이터_가상.pdf").write_bytes(pdf.read_bytes())


# ------------------------------------------------------------------ 2. DOCX 용역 계약서
def make_contract_docx():
    d = korean_doc()
    d.add_heading("데이터 분석 플랫폼 구축 용역 계약서", level=0)
    d.add_paragraph("발주자 주식회사 한빛데이터(이하 \"갑\")와 수급자 주식회사 푸른솔루션(이하 \"을\")은 아래와 같이 용역 계약을 체결한다. (가상 문서)")
    arts = [
        ("제1조(목적)", "이 계약은 갑의 데이터 분석 플랫폼 구축 용역을 을이 수행하는 데 필요한 사항을 정함을 목적으로 한다."),
        ("제2조(계약금액)", "계약금액은 금 이억삼천만원(₩230,000,000)으로 하며 부가가치세는 별도로 한다."),
        ("제3조(계약기간)", "계약기간은 2026년 4월 1일부터 2026년 9월 30일까지로 한다."),
        ("제4조(대금 지급)", "갑은 아래 표의 일정에 따라 을에게 대금을 지급한다."),
    ]
    for h, t in arts:
        d.add_heading(h, level=2)
        d.add_paragraph(t)
    add_table(d, [["구분", "비율", "금액", "지급 시기"],
                  ["선금", "30%", "69,000,000원", "계약 체결 후 14일 이내"],
                  ["중도금", "40%", "92,000,000원", "중간 검수 완료 후"],
                  ["잔금", "30%", "69,000,000원", "최종 검수 완료 후"]])
    arts2 = [
        ("제5조(지체상금)", "을이 계약기간 안에 용역을 완료하지 못하면 지체 1일마다 계약금액의 1000분의 1(0.1%)을 지체상금으로 갑에게 지급한다."),
        ("제6조(하자보수)", "을은 최종 검수일로부터 12개월 동안 무상으로 하자를 보수한다."),
        ("제7조(계약 해지)", "어느 한쪽이 계약을 해지하려면 30일 전에 상대방에게 서면으로 통지해야 한다."),
        ("제8조(비밀유지)", "을은 용역 수행 중 알게 된 갑의 정보를 계약 종료 후 3년 동안 제3자에게 누설해서는 안 된다."),
        ("제9조(분쟁 해결)", "이 계약에 관한 분쟁은 갑의 본사 소재지 관할 법원에서 해결한다."),
    ]
    for h, t in arts2:
        d.add_heading(h, level=2)
        d.add_paragraph(t)
    d.add_paragraph("2026년 3월 20일")
    d.save(OUT / "용역계약서_가상.docx")


# ------------------------------------------------------------------ 3. XLSX 예산
def make_budget_xlsx():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "부서별 예산"
    ws.append(["2026년 부서별 예산 (가상, 단위: 원)"])
    ws.append([])
    ws.append(["부서", "인건비", "운영비", "합계"])
    data = [("개발팀", 1250000000, 180000000), ("영업팀", 820000000, 240000000),
            ("인사팀", 410000000, 95000000), ("디자인팀", 380000000, 60000000)]
    for i, (n, a, b) in enumerate(data, start=4):
        ws.append([n, a, b, a + b])
    ws.append(["전체", sum(x[1] for x in data), sum(x[2] for x in data), sum(x[1] + x[2] for x in data)])
    for row in ws.iter_rows(min_row=4, min_col=2, max_col=4):
        for c in row:
            c.number_format = "#,##0"
    ws.column_dimensions["A"].width = 14
    for col in "BCD":
        ws.column_dimensions[col].width = 18
    ws2 = wb.create_sheet("분기별 매출")
    ws2.append(["분기", "매출 목표", "비고"])
    for q, v, note in [("1분기", 3200000000, "신규 고객 2곳"), ("2분기", 3500000000, "플랫폼 출시 준비"),
                       ("3분기", 4100000000, "플랫폼 출시"), ("4분기", 4600000000, "연말 갱신 계약")]:
        ws2.append([q, v, note])
    for row in ws2.iter_rows(min_row=2, min_col=2, max_col=2):
        for c in row:
            c.number_format = "#,##0"
    ws2.column_dimensions["B"].width = 18
    ws2.column_dimensions["C"].width = 20
    wb.save(OUT / "2026_예산_가상.xlsx")


# ------------------------------------------------------------------ 4. HWPX 사업계획서(표가 많은 한글 문서)
def make_plan_hwpx():
    write_hwpx(OUT / "사업계획서_가상.hwpx", [
        [
            "2026년 신규 사업 계획서 (가상)",
            "1. 사업 개요: 한빛데이터는 중소기업용 데이터 분석 구독 서비스 '한빛인사이트'를 2026년에 새로 출시한다.",
            "2. 사업 목표: 출시 첫해 매출 목표는 50억원이며 유료 고객사 120곳 확보를 목표로 한다.",
            "3. 추진 일정은 아래 표와 같다.",
            [["단계", "내용", "기간"], ["1단계", "서비스 기획", "2026.01 ~ 2026.03"],
             ["2단계", "플랫폼 개발", "2026.04 ~ 2026.08"], ["3단계", "정식 출시", "2026.09"]],
        ],
        [
            "4. 인력 계획: 신규 사업 전담 인력은 아래 표와 같이 10명으로 구성한다.",
            [["직군", "인원", "비고"], ["개발", "6명", "백엔드 3명, 프런트엔드 2명, 데이터 1명"], ["기획", "2명", ""], ["디자인", "2명", ""]],
            "5. 사업 예산: 총사업비는 12억원이며 항목별 예산은 아래 표와 같다.",
            [["항목", "금액"], ["인건비", "8억원"], ["장비 및 클라우드", "2억원"], ["마케팅", "2억원"]],
            "6. 위험 요인: 경쟁 서비스의 가격 인하와 핵심 개발 인력 이탈을 주요 위험으로 보고 분기마다 점검한다.",
        ],
    ], title="2026년 신규 사업 계획서")


# ------------------------------------------------------------------ 5. HWP 회의록(rhwp 로 생성)
HWP_JS = r"""
import fs from 'node:fs';
import { createRequire } from 'node:module';
const require = createRequire(process.argv[2] + '/');
globalThis.measureTextWidth = (font, text) => { const m = /(\d+(?:\.\d+)?)px/.exec(font); const s = m ? Number(m[1]) : 13; let w = 0; for (const ch of text) w += ch.codePointAt(0) >= 0x1100 ? s : s * 0.55; return w; };
const mod = await import(require.resolve('@rhwp/core'));
mod.initSync({ module: fs.readFileSync(require.resolve('@rhwp/core/rhwp_bg.wasm')) });
const d = mod.HwpDocument.createEmpty();
const lines = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
let p = 0;
const add = (t) => { if (p > 0) d.splitParagraph(0, p - 1, d.getParagraphLength(0, p - 1)); d.insertText(0, p, 0, t); p++; };
for (const l of lines.before) add(l);
add('');
const rows = lines.table;
d.createTable(0, p - 1, 0, rows.length, rows[0].length);
let ci = 0; for (const r of rows) for (const c of r) { d.insertTextInCell(0, p - 1, 0, ci, 0, 0, c); ci++; }
for (const l of lines.after) { d.splitParagraph(0, p - 1, d.getParagraphLength(0, p - 1)); d.insertText(0, p, 0, l); p++; }
fs.writeFileSync(process.argv[4], d.exportHwp());
"""


def make_minutes_hwp():
    import json
    data = {
        "before": [
            "2026년 1월 경영회의 회의록 (가상)",
            "일시: 2026년 1월 12일 14:00, 장소: 본사 3층 대회의실, 참석: 대표이사 외 4명",
            "안건 1. 재택근무 제도: 현행 주 2회 재택근무를 2026년에도 유지하기로 결정하였다.",
            "안건 2. 신규 채용: 신규 사업을 위해 4명(개발 3명, 영업 1명) 채용을 승인하였다.",
            "안건 3. 후속 조치는 아래 표와 같다.",
        ],
        "table": [["후속 조치", "담당", "기한"], ["채용 공고 게시", "인사팀", "1월 23일"], ["예산 재편성", "재무팀", "1월 30일"]],
        "after": ["다음 경영회의는 2026년 2월 9일 14:00에 열린다."],
    }
    hwp_dir = Path(__file__).resolve().parents[2] / "worker" / "hwp"
    with tempfile.TemporaryDirectory() as tmp:
        js = Path(tmp) / "gen.mjs"
        js.write_text(HWP_JS)
        lj = Path(tmp) / "lines.json"
        lj.write_text(json.dumps(data, ensure_ascii=False))
        subprocess.run(["node", str(js), str(hwp_dir / "node_modules"), str(lj), str(OUT / "회의록_가상.hwp")], check=True)


# ------------------------------------------------------------------ 6. 스캔 PDF(글자가 그림으로만 있음)
def find_font():
    for p in ["/usr/share/fonts/truetype/nanum/NanumGothic.ttf", "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
              "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"]:
        if os.path.exists(p):
            return p
    return None


SCAN_PAGES = [
    ["사내 시설 이용 안내 (가상)", "한빛데이터 총무팀", "",
     "1. 회의실 예약", "회의실은 사용일 3일 전까지 사내 포털에서 예약합니다.",
     "10인 이상 대회의실은 팀장 승인이 필요합니다.", "",
     "2. 출입 카드", "출입 카드를 잃어버리면 즉시 총무팀에 신고하고",
     "재발급 비용 15,000원을 부담합니다.", "",
     "3. 냉난방", "냉방은 26도, 난방은 20도를 기준으로 운영합니다."],
    ["사내 시설 이용 안내 (가상) - 2쪽", "",
     "4. 체력단련비", "헬스장 등 체력단련 시설 이용료를 월 50,000원까지 지원합니다.",
     "신청은 매월 5일까지 총무팀에 합니다.", "",
     "5. 보안 교육", "전 직원은 2026년 6월 30일까지 정보보안 교육을 이수해야 합니다.",
     "미이수자는 사내 시스템 접속이 제한됩니다.", "",
     "문의: 총무팀 내선 1234"],
]


def make_scan_pdf():
    """글자가 그림으로만 들어 있는 스캔 PDF. 실제 스캔처럼 약간 기울이고 잡음·JPEG 압축을 넣는다(OCR 평가용)."""
    import random
    random.seed(7)
    font_path = find_font()
    doc = pymupdf.open()
    for n, lines in enumerate(SCAN_PAGES):
        img = Image.new("L", (1240, 1754), 248)
        dr = ImageDraw.Draw(img)
        font = ImageFont.truetype(font_path, 30) if font_path else ImageFont.load_default()
        title = ImageFont.truetype(font_path, 40) if font_path else font
        for i, line in enumerate(lines):
            dr.text((110, 150 + i * 62), line, fill=35, font=title if i == 0 else font)
        img = img.rotate(0.6, resample=Image.BICUBIC, fillcolor=248)
        px = img.load()
        for _ in range(6000):  # 점 잡음
            x, y = random.randrange(img.width), random.randrange(img.height)
            px[x, y] = random.choice((90, 160, 200))
        with tempfile.NamedTemporaryFile(suffix=".jpg") as f:
            img.save(f.name, quality=70)
            page = doc.new_page(width=595, height=842)
            page.insert_image(page.rect, filename=f.name)
    doc.save(OUT / "스캔본_가상.pdf", garbage=4, deflate=True)


# ------------------------------------------------------------------ 7. 깨진 파일(PDF 시그니처만 맞음)
def make_broken_pdf():
    (OUT / "깨진파일.pdf").write_bytes(b"%PDF-1.7\n" + os.urandom(4096))


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    if sys.argv[1:] == ["scan"]:  # 스캔 PDF만 다시 만들기
        make_scan_pdf()
        sys.exit(0)
    make_rules_pdf()
    make_contract_docx()
    make_budget_xlsx()
    make_plan_hwpx()
    make_minutes_hwp()
    make_scan_pdf()
    make_broken_pdf()
    print("samples written to", OUT, file=sys.stderr)
