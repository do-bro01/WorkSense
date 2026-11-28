"""학술회 7분 버전(05_WorkSense.pptx) → 수업별 최종발표.pptx.

표지와 끝 장의 '인공지능전공 학술회'만 수업명으로 바꾼다. 사진·애니메이션은 그대로 둔다.

    uv run --no-project --with python-pptx python docs/presentation/scripts/make_final_pptx.py
"""
from pathlib import Path

from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]  # docs/presentation
SRC = ROOT / "학술회/05_WorkSense.pptx"
COURSES = [("인공지능서비스개발2", "인공지능서비스개발 II"), ("네트워크서비스", "네트워크서비스")]

for folder, course in COURSES:
    p = Presentation(SRC)
    n = 0
    for s in p.slides:
        for sh in s.shapes:
            if not sh.has_text_frame:
                continue
            for para in sh.text_frame.paragraphs:
                for r in para.runs:
                    if r.text == "인공지능전공 학술회":
                        r.text = course
                        n += 1
    assert n == 2, f"표지·끝 장 두 곳이어야 하는데 {n}곳"
    p.core_properties.title = f"WorkSense 최종발표 · {course}"
    out = ROOT / folder / "최종발표.pptx"
    p.save(out)
    print(out.relative_to(ROOT), "바꾼 곳", n)
