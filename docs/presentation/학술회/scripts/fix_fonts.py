"""pptx 안의 맥 전용 글꼴을 PowerPoint 기본 글꼴로 바꾼다 (학술회 공지: 발표 PC에서 깨지지 않게 기본 폰트만).

    python3 docs/presentation/학술회/scripts/fix_fonts.py docs/presentation/학술회/05_WorkSense.pptx [...]

zip 안의 XML에서 글꼴 이름만 바꾸고 나머지(사진, 애니메이션, 차트)는 그대로 복사한다.
- Apple SD Gothic Neo → 맑은 고딕 (Windows·Office 기본 한글 글꼴, Mac PowerPoint에도 들어 있음)
- Menlo → Consolas (고정폭, Office 기본)
- 테마의 동아시아 글꼴이 비어 있으면 맑은 고딕으로 채운다
"""

import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

SWAP = {
    'typeface="Apple SD Gothic Neo"': 'typeface="맑은 고딕"',
    'typeface="Menlo"': 'typeface="Consolas"',
}


def fix(path: Path) -> dict:
    counts = {k: 0 for k in SWAP}
    tmp = Path(tempfile.mkstemp(suffix=".pptx")[1])
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename.endswith(".xml"):
                text = data.decode("utf-8")
                for old, new in SWAP.items():
                    counts[old] += text.count(old)
                    text = text.replace(old, new)
                if item.filename.startswith("ppt/theme/"):
                    text = text.replace('<a:ea typeface=""/>', '<a:ea typeface="맑은 고딕"/>')
                data = text.encode("utf-8")
            zout.writestr(item, data)
    shutil.move(tmp, path)
    return counts


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        print(arg, fix(Path(arg)))
