"""pptx 발표자 메모 → 장별 대본 md. 사용: make_script.py 20 | 7"""
import re
import sys
from pathlib import Path

from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]
VER = sys.argv[1]
if VER == "20":
    PPTX, MD, TITLE = ROOT / "05_WorkSense_20분버전.pptx", ROOT / "05_WorkSense_20분버전_대본.md", "학술회 최종 발표 대본 (20분 버전)"
    DEMO = True
else:
    PPTX, MD, TITLE = ROOT / "05_WorkSense.pptx", ROOT / "05_WorkSense_대본.md", "학술회 최종 발표 대본 (7분 버전)"
    DEMO = False
NAV = {"WorkSense", "도입", "시스템", "딥러닝", "평가", "서비스", "마무리"}


def title_of(slide, i):
    for sh in slide.shapes:  # 제목은 위쪽(약 92px)에 있는 자리 표시자
        if sh.is_placeholder and sh.has_text_frame and sh.top < 2_000_000 and sh.text_frame.text.strip():
            return sh.text_frame.text.strip()
    texts = [sh.text_frame.text.strip() for sh in slide.shapes if sh.has_text_frame and sh.text_frame.text.strip() and sh.text_frame.text.strip() not in NAV]
    if any("감사합니다" in t for t in texts):
        return "감사합니다"
    return "표지" if i == 1 else texts[0].split("\n")[0]


p = Presentation(PPTX)
parts, total, main_end = [], 0, None
for i, s in enumerate(p.slides, 1):
    title = title_of(s, i)
    lines = [l for l in s.notes_slide.notes_text_frame.text.strip().split("\n") if l.strip()]
    spoken = " ".join(l for l in lines if not l.startswith("("))
    appendix = title.startswith("부록")
    if appendix and main_end is None:
        main_end = total
        parts.append("---\n\n# 부록 (질문이 나오면 보여 줄 장)\n")
    body = "\n".join(("> " + l) if not l.startswith("(") else l for l in lines)
    if appendix:
        parts.append(f"## {i}. {title}\n\n{body}\n")
        continue
    sec = 180 if (DEMO and "시연" in title) else max(10, round(len(spoken.replace(" ", "")) / 5.2 / 5) * 5)
    total += sec
    m, ss = divmod(total, 60)
    dur = (f"{sec // 60}분" + (f" {sec % 60}초" if sec % 60 else "")) if sec >= 60 else f"{sec}초"
    parts.append(f"## {i}. {title} · {dur} (누적 {m}:{ss:02d})\n\n{body}\n")
m, ss = divmod(main_end if main_end is not None else total, 60)

if DEMO:
    prep = """## 발표 전 준비 (김도형 맥북)

- ESP32와 센서를 휴대폰 핫스팟에 연결한다 (아이폰은 "호환성 최대화"를 켜고 핫스팟 설정 화면을 열어 둔다). 서버는 `uv run python scripts/run.py --lan`으로 켜고, 대시보드 환경 카드에 CO2·온습도·조도 값이 들어오는지 확인한다.
- 실시간 시연: 대시보드 **자세 보기 → 기준 자세 등록**(5초 준비 + 30초)을 미리 해 둔다.
- 기록 재생 시연: 터미널에 `uv run python scripts/run.py --demo`를 입력만 해 둔다 (시연용 시나리오를 10배속 재생, 화면 위에 '기록 재생' 표시).
- 맥 알림 허용을 확인하고 집중 모드(방해 금지)를 끈다.
"""
    lead = f"전체 약 {m}분 {ss}초 (시연 3분 포함, 말하는 속도 초당 약 5글자로 계산). 시간이 빠듯하면 6장(공기 판정)과 13장(권고 규칙) 설명을 줄인다. 7분 발표는 [05_WorkSense.pptx](05_WorkSense.pptx)와 [7분 대본](05_WorkSense_대본.md)을 쓴다."
else:
    prep = """## 발표 전 준비

- 실시간 시연은 하지 않는다. 9장 대시보드 화면이 시연을 대신한다.
- 질문이 나오면 감사합니다 장 뒤의 부록으로 넘긴다 (하드웨어 상세는 본편 5장, 혼동 행렬·다른 노트북은 부록, 권고 규칙·공기 판정·시연 흐름도 부록).
- 시간이 남으면 PowerPoint 발표자 보기에서 메모를 보며 부록 한 장을 더 보여 준다.
"""
    lead = f"본편 약 {m}분 {ss}초 (말하는 속도 초당 약 5글자로 계산). 20분 발표용 자료는 [05_WorkSense_20분버전.pptx](05_WorkSense_20분버전.pptx)와 [20분 대본](05_WorkSense_20분버전_대본.md)이다."

head = f"""# {TITLE}

[{PPTX.name}]({PPTX.name})의 장별 대본이다. 발표자는 김도형이다. `>`로 시작하는 줄이 소리 내어 말하는 문장이고, 괄호 안은 발표자 행동이다. 같은 문장이 pptx 각 장의 발표자 메모에 있어 PowerPoint 발표자 보기에서 볼 수 있다. 숫자의 출처는 [05_WorkSense_수치출처.md](05_WorkSense_수치출처.md)에 있다.

{lead}

{prep}
---

"""
MD.write_text(head + "\n".join(parts), encoding="utf-8")
print(MD.name, f"{m}분 {ss}초")
