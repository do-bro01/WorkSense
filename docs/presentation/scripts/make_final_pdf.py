"""최종발표.pptx → 최종발표.pdf (LibreOffice).

- 이 맥에는 맑은 고딕·Consolas가 없어서(PowerPoint 앱 안에만 있음) LibreOffice가 붓글씨체로 바꾼다.
  PDF용 임시 사본에서만 글꼴을 Apple SD 산돌고딕 Neo·Menlo로 (LibreOffice는 한글 이름만 찾는다) 바꾼다. 제출용 pptx는 그대로.
- LibreOffice가 테마 글꼴(+mn-lt/+mn-ea)을 제대로 못 읽어서, 같은 사본에서 글자마다 latin·ea 글꼴을 직접 적는다.
- 6장 사진은 '클릭하면 사라짐' 애니메이션이라 PDF에서는 내용을 가린다. 사진 쪽 → 내용 쪽 두 쪽으로 펼친다 (18장 → 19쪽).

    uv run --no-project --with python-pptx --with pypdf python docs/presentation/scripts/make_final_pdf.py docs/presentation/인공지능서비스개발2
    uv run --no-project --with python-pptx --with pypdf python docs/presentation/scripts/make_final_pdf.py docs/presentation/네트워크서비스

맥 전용이다 (LibreOffice 위치, Apple SD 산돌고딕 Neo).
"""
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pypdf import PdfReader, PdfWriter

SOFF = "/Applications/LibreOffice.app/Contents/MacOS/soffice"
FONTS = [("맑은 고딕", "Apple SD 산돌고딕 Neo"), ("Consolas", "Menlo")]

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
BODY = FONTS[0][1]
MONO = FONTS[1][1]

def pin_fonts(xml: str) -> str:
    """글자 속성마다 latin·ea 글꼴을 직접 적는다 (테마 글꼴을 LibreOffice가 잘못 고르는 문제)."""
    root = etree.fromstring(xml.encode("utf-8"))
    for tag in ("rPr", "defRPr", "endParaRPr"):
        for rpr in root.iter(f"{{{A}}}{tag}"):
            latin = rpr.find(f"{{{A}}}latin")
            face = latin.get("typeface") if latin is not None else None
            mono = face == MONO
            want = MONO if mono else BODY
            if latin is None or face.startswith("+"):
                if latin is None:
                    latin = etree.Element(f"{{{A}}}latin")
                    # 스키마 순서: ln, fill, effect, highlight, uLnTx.., latin, ea, cs, sym, hlink..
                    anchor = None
                    for name in ("sym", "hlinkClick", "hlinkMouseOver", "rtl", "extLst"):
                        anchor = rpr.find(f"{{{A}}}{name}")
                        if anchor is not None:
                            break
                    if anchor is not None:
                        anchor.addprevious(latin)
                    else:
                        rpr.append(latin)
                latin.set("typeface", want)
            ea = rpr.find(f"{{{A}}}ea")
            if ea is None:
                ea = etree.Element(f"{{{A}}}ea")
                latin.addnext(ea)
            ea.set("typeface", BODY)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True).decode("utf-8")

folder = Path(sys.argv[1])
tmp = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(tempfile.mkdtemp(prefix="final_pdf_"))
src = folder / "최종발표.pptx"
tmp.mkdir(parents=True, exist_ok=True)

def swap_fonts(pptx_in: Path, pptx_out: Path):
    with zipfile.ZipFile(pptx_in) as zi, zipfile.ZipFile(pptx_out, "w", zipfile.ZIP_DEFLATED) as zo:
        for item in zi.infolist():
            data = zi.read(item.filename)
            if item.filename.endswith(".xml"):
                s = data.decode("utf-8")
                for a, b in FONTS:
                    s = s.replace(f'typeface="{a}"', f'typeface="{b}"')
                if item.filename.startswith(("ppt/slides/slide", "ppt/charts/", "ppt/slideLayouts/", "ppt/slideMasters/")):
                    s = pin_fonts(s)
                data = s.encode("utf-8")
            zo.writestr(item, data)

def to_pdf(pptx: Path, outdir: Path) -> PdfReader:
    outdir.mkdir(parents=True, exist_ok=True)
    subprocess.run([SOFF, "--headless", "--convert-to", "pdf", "--outdir", str(outdir), str(pptx)], check=True, capture_output=True)
    return PdfReader(outdir / (pptx.stem + ".pdf"))

# A: 그대로 (6장 사진 보임)
swap_fonts(src, tmp / "a.pptx")
a = to_pdf(tmp / "a.pptx", tmp / "a")
# B: 6장 사진을 뺀 것 (클릭 뒤 화면)
p = Presentation(src)
pic = [sh for sh in p.slides[5].shapes if sh.shape_id == 52 and sh.shape_type == 13]
assert len(pic) == 1
pic[0]._element.getparent().remove(pic[0]._element)
p.save(tmp / "b0.pptx")
swap_fonts(tmp / "b0.pptx", tmp / "b.pptx")
b = to_pdf(tmp / "b.pptx", tmp / "b")

w = PdfWriter()
for i in range(6): w.add_page(a.pages[i])
w.add_page(b.pages[5])
for i in range(6, len(a.pages)): w.add_page(a.pages[i])
w.add_metadata({"/Title": Presentation(src).core_properties.title, "/Author": "김도형, 이동규"})
with open(folder / "최종발표.pdf", "wb") as f:
    w.write(f)
print(folder, len(a.pages), "->", len(w.pages))
