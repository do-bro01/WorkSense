"""맑은 고딕으로 바꾼 뒤 줄이 늘어나는 문단만 글자 크기를 줄여 원래 줄 수에 맞춘다.

    uv run --no-project --with python-pptx --with pillow python docs/presentation/학술회/scripts/fit_text.py <원래 글꼴 pptx> <고칠 pptx>

원래 글꼴(Apple SD Gothic Neo)로 잰 줄 수를 기준으로, 맑은 고딕 폭이 그 줄 수에 들어가도록 0.5pt 단위로 줄인다.
글꼴 폭은 Mac PowerPoint에 들어 있는 맑은 고딕 파일로 잰다. 칸 크기와 위치, 애니메이션은 건드리지 않는다.
"""

import math
import sys

from PIL import ImageFont
from pptx import Presentation
from pptx.util import Pt

DF = "/Applications/Microsoft PowerPoint.app/Contents/Resources/DFonts/"
APPLE = "/System/Library/Fonts/AppleSDGothicNeo.ttc"
SCALE = 4
_cache = {}


def font(kind, bold, size_pt):
    key = (kind, bold, round(size_pt * SCALE))
    if key not in _cache:
        if kind == "malgun":
            _cache[key] = ImageFont.truetype(DF + ("malgunbd.ttf" if bold else "malgun.ttf"), key[2])
        else:
            _cache[key] = ImageFont.truetype(APPLE, key[2], index=6 if bold else 0)
    return _cache[key]


def width(kind, runs, factor=1.0):
    total = 0.0
    for r in runs:
        sz = (r.font.size.pt if r.font.size else 18) * factor
        total += font(kind, bool(r.font.bold), sz).getlength(r.text) / SCALE
    return total


def avail(sh):
    bp = sh.text_frame._txBody.bodyPr
    return (sh.width - int(bp.get("lIns", 91440)) - int(bp.get("rIns", 91440))) / 12700


ref, target = Presentation(sys.argv[1]), Presentation(sys.argv[2])
changed = 0
for i, (rs, ts) in enumerate(zip(ref.slides, target.slides), 1):
    rshapes = {sh.shape_id: sh for sh in rs.shapes}
    for sh in ts.shapes:
        if not sh.has_text_frame or sh.shape_id not in rshapes or not sh.text_frame.text.strip():
            continue
        a = avail(sh)
        if a <= 0:
            continue
        for rp, tp in zip(rshapes[sh.shape_id].text_frame.paragraphs, sh.text_frame.paragraphs):
            if not tp.runs or rp.text != tp.text:
                continue
            lines = max(1, math.ceil(width("apple", rp.runs) / a))
            wm = width("malgun", tp.runs)
            if wm <= lines * a * 0.98:
                continue
            factor = lines * a * 0.97 / wm
            for r in tp.runs:
                old = r.font.size.pt if r.font.size else 18
                r.font.size = Pt(max(8, math.floor(old * factor * 2) / 2))
            changed += 1
            print(f"{i}장 '{tp.text[:30]}' {old:g}pt → {tp.runs[-1].font.size.pt:g}pt")
target.save(sys.argv[2])
print("고친 문단", changed)
