"""WorkSense_김도형.pptx(11/18 학술회 자료, 가정값) → 05_WorkSense.pptx (실측값).

숫자는 docs/figures/model/results.json(tune), extra.json(추가 평가)에서 읽는다.
"""
import json
import tempfile
import re
import subprocess
import sys
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.util import Pt

ROOT = Path(__file__).resolve().parents[4]
SRC = ROOT / "docs/presentation/학술회/WorkSense_김도형.pptx"
OUT = ROOT / "docs/presentation/학술회/05_WorkSense_20분버전.pptx"
R = json.loads((ROOT / "docs/figures/model/results.json").read_text())
X = json.loads((ROOT / "docs/figures/model/extra.json").read_text())
TESTS = int(sys.argv[1]) if len(sys.argv) > 1 else 0
TEAL, GRAY, INK = RGBColor(0x0C, 0x95, 0x8A), RGBColor(0xB4, 0xBD, 0xC6), RGBColor(0x0F, 0x1A, 0x26)


def f2(v):  # 0.xx
    return f"{v:.2f}"


def pc(v, d=0):
    return f"{v * 100:.{d}f}%"


# ---------- 숫자 ----------
full_f = R["full"]["frame"]
full_w = R["full"]["window"]
F1_FRAME = full_f["bad_f1"]["mean"]
F1_WIN = full_w["bad_f1"]["mean"]
ACC = full_f["accuracy"]["mean"]
MACRO = full_f["macro_f1"]["mean"]
FA_MLP = full_f["looking_down_false_alarm"]["mean"]
RULE_F1 = X["overall"]["rule"]["bad_f1"]
RULE_FA = X["overall"]["rule"]["looking_down_false_alarm"]
LR_MACRO = X["overall"]["lr"]["macro_f1"]
EXAM_MACRO = R["exam"]["chosen"]["mlp"]["frame"]["macro_f1"]["mean"]
EXAM_F1 = R["exam"]["chosen"]["mlp"]["frame"]["bad_f1"]["mean"]
INP_EXAM_MACRO = R["input_exp"]["exam"]["frame"]["macro_f1"]["mean"]
INP_EXAM_F1 = R["input_exp"]["exam"]["frame"]["bad_f1"]["mean"]
LAP_F1 = X["device"]["laptop"]["bad_f1"]
LAP_MACRO = X["device"]["laptop"]["macro_f1"]
MAC_F1 = X["device"]["mac"]["bad_f1"]
FACE_MACRO = X["face_only_on_shoulder_frames"]["macro_f1"]
BOTH_MACRO = X["face_shoulder_on_shoulder_frames"]["macro_f1"]
FRAMES = R["frames"]
NP = R["participants"]
NLAP = 8  # 이동규 노트북 P12~P19
NMAC = NP - NLAP
NEXCL = sum(1 for _ in (ROOT / "data/excluded").rglob("*.jsonl.gz"))
CHOSEN = R["chosen"]
hist = R["curve"]["chosen"]
BEST_EP = min(hist, key=lambda h: h["val_loss"])["epoch"]
HID = " → ".join(str(h) for h in CHOSEN["hidden"])
print(f"F1 frame {F1_FRAME:.3f} window {F1_WIN:.3f} acc {ACC:.3f} macro {MACRO:.3f} FA {FA_MLP:.3f} rule F1 {RULE_F1:.3f} FA {RULE_FA:.3f}")
print(f"exam macro {EXAM_MACRO:.3f} F1 {EXAM_F1:.3f} → input {INP_EXAM_MACRO:.3f} / {INP_EXAM_F1:.3f}; face {FACE_MACRO:.3f} both {BOTH_MACRO:.3f}; best ep {BEST_EP}")

prs = Presentation(SRC)
S = {i + 1: s for i, s in enumerate(prs.slides)}
missing = []


def para_iter(slide):
    for sh in slide.shapes:
        if sh.has_text_frame:
            for p in sh.text_frame.paragraphs:
                yield sh, p


def set_para(p, text):
    runs = p.runs
    runs[0].text = text
    for r in runs[1:]:
        r._r.getparent().remove(r._r)


def rep(n, old, new):
    """n장에서 문단 글자가 old와 같은 것을 new로 (서식 유지)."""
    hit = 0
    for _, p in para_iter(S[n]):
        if p.text == old and p.runs:
            set_para(p, new)
            hit += 1
    if not hit:
        missing.append((n, old))


def note(n, pairs):
    """n장 발표자 메모에서 글자 바꾸기."""
    tf = S[n].notes_slide.notes_text_frame
    for p in tf.paragraphs:
        t = p.text
        nt = t
        for a, b in pairs:
            nt = nt.replace(a, b)
        if nt != t and p.runs:
            set_para(p, nt)
    joined = tf.text
    for a, _ in pairs:
        if a in joined:
            missing.append((n, f"메모에 남음: {a}"))


def set_note(n, text):
    tf = S[n].notes_slide.notes_text_frame
    ps = tf.paragraphs
    set_para(ps[0], text)
    for p in ps[1:]:
        p._p.getparent().remove(p._p)


def chart(n, idx):
    return [sh for sh in S[n].shapes if sh.has_chart][idx].chart


def chart_title(c, text):
    p = c.chart_title.text_frame.paragraphs[0]
    set_para(p, text)


def bar_colors(series, colors):
    for i, col in enumerate(colors):
        pt = series.points[i]
        pt.format.fill.solid()
        pt.format.fill.fore_color.rgb = col


# ---------- 1 표지 ----------
# 표지: 경고 문구 칸 대신 메인 화면 모형 (2026-11-24 사용자 요청). 2장 카드를 복제해 평소 상태 값으로
import copy as _copy
from pptx.dml.color import RGBColor as _RGB
from pptx.enum.dml import MSO_THEME_COLOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Emu as _Emu, Pt as _Pt

PXE = 12192000 / 1333


def px(v):
    return _Emu(round(v * PXE))


def next_id(slide):
    return max(int(e.get("id")) for e in slide.shapes._spTree.iter("{http://schemas.openxmlformats.org/presentationml/2006/main}cNvPr")) + 1


def clone(src, dst, k, sx, sy, dx, dy):
    """src 도형을 dst 장에 복제: (x - sx) * k + dx 위치, 크기·글자 k배."""
    el = _copy.deepcopy(src._element)
    dst.shapes._spTree.append(el)
    sh = dst.shapes[-1]
    el.xpath("./*[1]/p:cNvPr")[0].set("id", str(next_id(dst)))
    sh.left = px((src.left / PXE - sx) * k + dx)
    sh.top = px((src.top / PXE - sy) * k + dy)
    sh.width = px(src.width / PXE * k)
    sh.height = px(src.height / PXE * k)
    if sh.has_text_frame:
        for para in sh.text_frame.paragraphs:
            for r in para.runs:
                if r.font.size:
                    r.font.size = _Pt(int(r.font.size.pt * k * 2) / 2)
    return sh


def box(slide, x, y, w, h, fill=None, line=None, radius=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE):
    sh = slide.shapes.add_shape(shape, px(x), px(y), px(w), px(h))
    if fill is None:
        sh.fill.background()
    else:
        sh.fill.solid()
        sh.fill.fore_color.rgb = fill
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line
        sh.line.width = _Pt(0.75)
    if radius is not None and shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        sh.adjustments[0] = radius
    sh.shadow.inherit = False
    return sh


def text(slide, x, y, w, h, t, size, color=None, bold=False, theme=None, align=None):
    tb = slide.shapes.add_textbox(px(x), px(y), px(w), px(h))
    tf = tb.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.word_wrap = True
    para = tf.paragraphs[0]
    if align:
        para.alignment = align
    r = para.add_run()
    r.text = t
    r.font.size = _Pt(size)
    r.font.bold = bold
    if theme is not None:
        r.font.color.theme_color = theme
    elif color is not None:
        r.font.color.rgb = color
    return tb


cov, s2 = S[1], S[2]
net = next(sh for sh in cov.shapes if sh.name == "engine-network")
for sh in list(cov.shapes):
    name = sh.name
    txt = sh.text_frame.text if sh.has_text_frame else ""
    if name in ("cover-rec",) or txt in ("판단 엔진", "지금 할 일", "지금 일어나서 창문을 열고 5분 쉬세요.", "자세가 화면 쪽으로 숙여짐", "CO2 1,191ppm 상승 중", "→ 행동 1개") \
            or (sh.shape_type == 1 and 360 <= sh.top / PXE <= 530):
        sh._element.getparent().remove(sh._element)
for sh in cov.shapes:
    t = sh.text_frame.text if sh.has_text_frame else ""
    if t == "개인 작업환경 관리 시스템":
        sh.top = px(128)
    elif t.startswith("자세·실내 공기"):
        sh.top = px(208)
    elif t in ("김도형, 이동규", "인공지능전공 학술회"):
        sh.top = px(676)
LINE, BG = _RGB(0xDC, 0xE1, 0xE6), _RGB(0xF4, 0xF6, 0xF8)
TEAL, INKC, MUTED = _RGB(0x0C, 0x95, 0x8A), _RGB(0x0F, 0x1A, 0x26), _RGB(0x56, 0x62, 0x6E)
FX, FY, FW, FH = 60, 262, 1213, 398
frame = box(cov, FX, FY, FW, FH, fill=_RGB(0xEE, 0xF1, 0xF4), line=LINE, radius=0.03)
# 머리줄: 로고, 메뉴, 상태
logo = next(sh for sh in cov.shapes if sh.name == "brand-mark")
lg = clone(logo, cov, 0.48, logo.left / PXE, logo.top / PXE, FX + 20, FY + 14)
text(cov, FX + 50, FY + 15, 120, 24, "WorkSense", 12, color=INKC, bold=True)
navx = FX + 175
box(cov, navx, FY + 11, 330, 30, fill=_RGB(0xE3, 0xE7, 0xEB), radius=0.5)
box(cov, navx + 4, FY + 14, 78, 24, fill=_RGB(0xFF, 0xFF, 0xFF), radius=0.5)
for j, lab in enumerate(("대시보드", "자세 보기", "데이터 수집", "설정")):
    from pptx.enum.text import PP_ALIGN
    text(cov, navx + 4 + j * 80, FY + 18, 78, 20, lab, 9.5, color=INKC if j == 0 else MUTED, bold=j == 0, align=PP_ALIGN.CENTER)
text(cov, FX + FW - 330, FY + 18, 130, 20, "● 센서   ● 카메라", 9.5, color=MUTED, align=PP_ALIGN.RIGHT)
box(cov, FX + FW - 182, FY + 11, 162, 30, fill=_RGB(0xFF, 0xFF, 0xFF), line=LINE, radius=0.5)
text(cov, FX + FW - 182, FY + 18, 162, 20, "● 통합 상태 · 정상", 9.5, color=TEAL, bold=True, align=PP_ALIGN.CENTER)
# 지금 상태 칸 (2장 카드 모양 복제 + 청록 띠)
card = next(sh for sh in s2.shapes if sh.name == "card-env")
hero = clone(card, cov, 1, card.left / PXE, card.top / PXE, FX + 16, FY + 52)
hero.width, hero.height = px(FW - 32), px(82)
box(cov, FX + 16, FY + 52, 6, 82, fill=TEAL, radius=None, shape=MSO_SHAPE.RECTANGLE)
text(cov, FX + 42, FY + 61, 200, 18, "지금 상태", 10, color=TEAL, bold=True)
text(cov, FX + 42, FY + 78, 600, 30, "지금은 괜찮습니다", 18, color=INKC, bold=True)
text(cov, FX + 42, FY + 108, 600, 18, "환경과 자세 모두 기준 안에 있습니다.", 10, color=MUTED)
# 평소 상태라 초록 점만 있는 판단 엔진 그림 (실제 대시보드 '판정 안정' 화면에서 캡처, 2026-11-24)
cov.shapes._spTree.remove(net._element)
cov.shapes.add_picture(str(ROOT / "docs/figures/engine_network_정상.png"), px(FX + FW - 112), px(FY + 56), px(74), px(74)).name = "engine-network-stable"
# 환경·자세·작업 시간 카드 (2장 카드와 안의 글자를 복제, 0.95배)
K = 1181 / 1213
CARD_IDS = range(14, 41)
for sh in s2.shapes:
    if sh.shape_id in CARD_IDS:
        c = clone(sh, cov, K, 60, 189, FX + 16, FY + 146)
        t = c.text_frame.text if c.has_text_frame else ""
        runs = [r for para in c.text_frame.paragraphs for r in para.runs] if c.has_text_frame else []
        if t.startswith("1,450"):
            runs[0].text = "820"
        elif t == "주의 · 오르는 중":
            runs[0].text = "정상"
            runs[0].font.color.theme_color = MSO_THEME_COLOR.ACCENT_1
        elif t == "BAD":
            runs[0].text = "GOOD"
            runs[0].font.color.theme_color = MSO_THEME_COLOR.ACCENT_1
        elif t == "거북목 (나쁜 자세)":
            runs[0].text = "바른 자세"
        elif t == "18분째":
            runs[0].text = "12분째"
        elif t == "+31%":
            runs[0].text = "+2%"
        elif t == "01:52":
            runs[0].text = "00:52"
        elif t == "연속 착석 112분 · 휴식 0회":
            runs[0].text = "연속 착석 52분 · 휴식 1회"
            runs[0].font.color.theme_color = MSO_THEME_COLOR.ACCENT_1
        elif sh.shape_id == 26:  # 자세 점
            c.fill.solid(); c.fill.fore_color.rgb = TEAL; c.line.fill.background()
        elif sh.shape_id == 19:  # CO2 막대 채움 (820 / 2000)
            c.width = px(324 * K * 820 / 2000); c.fill.solid(); c.fill.fore_color.rgb = TEAL; c.line.fill.background()
        elif sh.shape_id == 37:  # 착석 막대 채움 (52 / 100)
            c.width = px(324 * K * 52 / 100); c.fill.solid(); c.fill.fore_color.rgb = TEAL; c.line.fill.background()
set_note(1, (
    "안녕하세요, 인공지능전공 김도형입니다. 저희는 노트북 앞에서 오래 일하는 사람을 위한 개인 작업환경 관리 시스템, WorkSense를 만들었습니다. "
    "화면은 WorkSense의 메인 화면입니다. 실내 공기, 자세, 작업 시간을 한 화면에서 보고, 맨 위에 지금 할 행동을 알려 줍니다. "
    "오늘은 센서와 직접 학습한 자세 모델, 그리고 그 평가 결과를 보여드리겠습니다."
))

# ---------- 3 핵심 결과 ----------
rep(3, "ESP32로 5초마다 측정·전송", "ESP32로 10초마다 측정·전송")
rep(3, "30명", f"{NP}명")
rep(3, "맥북 15명 · 윈도우 15명", f"맥북 {NMAC}명 · 윈도우 8명")
rep(3, "F1 0.92", f"F1 {f2(F1_WIN)}")
rep(3, "나쁜 자세 판정, 기준값 규칙 0.64에서 향상", f"나쁜 자세 판정(5초 묶음), 기준값 규칙 {f2(RULE_F1)}에서 향상")
rep(3, "41%↓", f"{RULE_FA * 100:.0f}→{FA_MLP * 100:.0f}%")
rep(3, "묶은 알림으로 알림 감소", "필기 오경보 감소")
rep(3, "1주 실사용, 잘못된 알림 11%", "필기를 거북목으로 잘못 잡는 비율, 규칙 대비")
set_note(3, (
    "WorkSense의 핵심 결과를 먼저 말씀드리겠습니다. 첫째, ESP32에 CO2, 온습도, 조도 센서를 연결해서 실내 공기를 실제로 측정합니다. "
    f"둘째, {NP}명의 자세 데이터를 직접 모았습니다. 제 맥북에서 {NMAC}명, 이동규 노트북에서 8명입니다. "
    f"셋째, 그 데이터로 자세를 판정하는 딥러닝 모델을 직접 학습시켜서, 처음 보는 사람에 대한 나쁜 자세 판정 F1을 5초 단위 판정 기준 {f2(F1_WIN)}까지 올렸습니다. 사람이 정한 기준값 규칙은 {f2(RULE_F1)}였습니다. "
    f"넷째, 노트에 필기하는 모습을 거북목으로 잘못 잡는 비율을 규칙의 {pc(RULE_FA)}에서 {pc(FA_MLP)}로 줄였습니다. 잘못된 알림이 그만큼 줄어든다는 뜻입니다."
))

# ---------- 4 구조 ----------
rep(4, "CO2·온습도·조도를 5초마다 전송", "CO2·온습도·조도를 10초마다 전송")
rep(4, "영상은 저장하지 않고 노트북 밖으로 보내지 않음. 서버와 판단 규칙은 자동 테스트 437개로 검증",
    f"영상은 저장하지 않고 노트북 밖으로 보내지 않음. 서버, 판단 규칙, 학습 코드는 자동 테스트 {TESTS}개로 검증")
note(4, [("437개", f"{TESTS}개")])

# ---------- 5 하드웨어 ----------
rep(5, "5초마다 Wi-Fi HTTP", "10초마다 Wi-Fi HTTP")
rep(5, "MH-Z19C", "SCD40·SCD41")
rep(5, "CO2 (적외선 방식)", "CO2 (광음향 방식)")
rep(5, "UART, 5V 전원", "I2C 0x62, 3.3V")
set_note(5, (
    "하드웨어입니다. 왼쪽 사진이 빵판 위에 ESP32와 센서를 연결한 모습이고, 오른쪽 위는 부품을 하나씩 찍은 사진입니다. "
    "검은색이 ESP32 보드, 은색 부품이 달린 것이 CO2 센서, 보라색이 온습도 센서 SHT31, 파란색이 조도 센서 BH1750입니다. CO2 센서는 처음에 MH-Z19C를 계획했는데, 국내에서 구할 수 있는 제품이 커넥터 케이블 타입이라 빵판에 꽂을 수 없었습니다. 그래서 핀이 나온 SCD40·SCD41 모듈로 바꿨습니다. "
    "세 센서 모두 I2C 선 두 가닥을 같이 쓰고, 주소로 구별합니다. "
    "ESP32는 10초마다 측정값을 휴대폰 핫스팟을 거쳐 노트북 서버로 보냅니다. 학교 Wi-Fi는 기기끼리 통신이 막혀 있어서 핫스팟을 씁니다. 전송이 실패해도 측정은 멈추지 않고 다시 보내도록 만들었습니다. "
    "CO2 센서는 켠 뒤 약 5초가 지나야 첫 값이 나와서, 그 전에는 값을 비워서 보냅니다."
))

# ---------- 5장 부품 사진 4장 ----------
import copy
from PIL import Image
from pptx.util import Emu

HW = ROOT / "docs/figures/hardware"
CROP = Path(tempfile.gettempdir()) / "worksense_deck_crops"
CROP.mkdir(exist_ok=True)
# (파일, 정사각형 중심 x·y 비율, 한 변 = 가로 폭의 비율, 설명)
PHOTOS = [
    ("hw6_ESP32_개발보드.jpg", 0.48, 0.47, 0.74, "ESP32 (보드)"),
    ("hw4_SCD4x_CO2센서.jpg", 0.49, 0.48, 0.62, "SCD40·SCD41 (CO2)"),
    ("hw3_SHT31_온습도센서.jpg", 0.55, 0.50, 0.48, "SHT31 (온습도)"),
    ("hw5_BH1750_조도센서_단품.jpg", 0.45, 0.51, 0.62, "BH1750 (조도)"),
]
s5 = S[5]
PX = 12192000 / 1333
old_caption = next(sh for sh in s5.shapes if sh.has_text_frame and sh.text_frame.text == "BH1750 (조도)")
cap_xml = copy.deepcopy(old_caption._element)
for sh in list(s5.shapes):
    name = sh.name
    txt = sh.text_frame.text if sh.has_text_frame else ""
    if name in ("photo-bh1750", "photo-sht31", "hw-flow") or txt in ("BH1750 (조도)", "SHT31 (온습도)", "전송", "10초마다 Wi-Fi HTTP") or txt.startswith("휴대폰 핫스팟"):
        sh._element.getparent().remove(sh._element)
x0, y0, W, gap = 600, 180, 673, 14
tile = (W - 3 * gap) / 4
for k, (fname, cx, cy, side, label_text) in enumerate(PHOTOS):
    im = Image.open(HW / fname).convert("RGB")
    a = side * im.width
    l, t = cx * im.width - a / 2, cy * im.height - a / 2
    l, t = max(0, min(l, im.width - a)), max(0, min(t, im.height - a))
    out = CROP / f"hw{k}.jpg"
    im.crop((round(l), round(t), round(l + a), round(t + a))).resize((900, 900)).save(out, quality=88)
    x = x0 + k * (tile + gap)
    s5.shapes.add_picture(str(out), Emu(round(x * PX)), Emu(round(y0 * PX)), Emu(round(tile * PX)), Emu(round(tile * PX)))
    cap = copy.deepcopy(cap_xml)
    s5.shapes._spTree.append(cap)
    shp = s5.shapes[-1]
    shp._element.nvSpPr.cNvPr.id = max(int(e.get('id')) for e in s5.shapes._spTree.iter('{http://schemas.openxmlformats.org/presentationml/2006/main}cNvPr')) + 1
    shp.left, shp.top, shp.width = Emu(round(x * PX)), Emu(round((y0 + tile + 6) * PX)), Emu(round(tile * PX))
    set_para(shp.text_frame.paragraphs[0], label_text)
rep(5, "빵판에 ESP32와 센서 연결", "빵판에 ESP32와 센서 연결 · 10초마다 휴대폰 핫스팟으로 노트북 서버에 전송")

# ---------- 6 공기 판정 ----------
chart_title(chart(6, 0), "CO2 판정 예시 (가상의 값, ppm, 가로축 분)")
rep(6, "창문 열기 → 10분 만에 800대", "예시: 창문 열기 → 기준 아래로 회복")
rep(6, "CO2 센서 예열 1분, 끊긴 값은 판정에서 제외", "CO2 첫 값 전(약 5초)과 끊긴 값은 판정에서 제외")
note(6, [("오른쪽 그래프는 실제로 방에서 작업하면서 잰 CO2입니다. 창문을 닫고 일하면 한 시간 반 만에 1,600을 넘었고, 권고를 따라 창문을 연 뒤 10분 만에 800대로 떨어졌습니다.",
          "오른쪽 그래프는 판정 방식을 보여 주는 예시 값입니다. 창문을 닫고 일하면 CO2가 계속 오르다가, 창문을 열면 기준 아래로 빠르게 내려가는 모양입니다. 실제로 창문을 닫은 방에서 재 보니 CO2가 1,900ppm 안팎이었습니다.")])

# ---------- 8 데이터 ----------
rep(8, "30명의 자세 데이터 직접 수집", f"{NP}명의 자세 데이터 직접 수집")
rep(8, "30명", f"{NP}명")
rep(8, "맥북 15명 · 윈도우 노트북 15명", f"맥북 {NMAC}명 · 윈도우 노트북 8명")
rep(8, "약 54,000", f"{FRAMES:,}")
rep(8, "학습 프레임 (초당 약 7.5장)", f"학습 프레임 (지시와 다른 {NEXCL}구간 제외)")
rep(8, "짝수 번호는 노트북 아래에 책을 받쳐 높임", "참가자 절반은 노트북 아래에 책을 받쳐 높임")
note(8, [("제 맥북에서 15명, 이동규 노트북에서 15명, 모두 30명을 찍었습니다.",
          f"제 맥북에서 {NMAC}명, 이동규 노트북에서 8명, 모두 {NP}명을 찍었습니다. 찍은 뒤에는 자세를 지시와 다르게 취한 {NEXCL}개 구간을 숫자로 확인해 뺐습니다. 예를 들어 '목 빼기'인데 고개만 숙인 구간입니다. 학습에 쓴 프레임은 {FRAMES:,}개입니다."),
         ("짝수 번호는", "참가자 절반은")])

# ---------- 9 모델 구조 ----------
rep(9, "직접 학습. 은닉층 64 → 32, 자세 4가지 확률", f"직접 학습. 은닉층 {HID}, 자세 4가지 확률")
for _, p in para_iter(S[9]):
    if "30명 데이터로 학습 가능" in p.text:
        set_para(p, p.text.replace("30명 데이터로 학습 가능", f"{NP}명 데이터로 학습 가능"))
    if "모델 파일 수백 KB" in p.text:
        set_para(p, p.text.replace("모델 파일 수백 KB", "모델 파일 수십 KB"))
note(9, [("30명", f"{NP}명"), ("수백 KB", "수십 KB"), ("수백 킬로바이트", "수십 킬로바이트")])

# BAD 기준 3분 → 1분 (2026-11-24 사용자 결정)
rep(9, "30초 이어지면 WARNING, 3분이면 BAD", "30초 이어지면 WARNING, 1분이면 BAD")
note(9, [("3분 이어지면 BAD", "1분 이어지면 BAD")])

# ---------- 10 학습 기법 ----------
c = chart(10, 0)
exps = {e["name"]: e["scores"]["frame"]["bad_f1"]["mean"] for e in R["experiments"]}
rows = [
    ("SGD", exps["SGD"]),
    ("SGD+Momentum", exps["SGD+Momentum"]),
    ("Adam", exps["Adam"]),
    ("AdamW (기준)", exps["기준 (AdamW, 드롭아웃 0.2, 64-32)"]),
    ("드롭아웃 0 → 0.5", exps["드롭아웃 0.5"]),
    ("배치 정규화", exps["배치 정규화"]),
    ("데이터 증강", exps["증강: 셋 다"]),
    ("최종 조합", R["tune_chosen"]["frame"]["bad_f1"]["mean"]),
]
cd = CategoryChartData()
cd.categories = [r[0] for r in rows]
cd.add_series("나쁜 자세 F1", [round(r[1], 3) for r in rows])
c.replace_data(cd)
chart_title(c, "기법별 나쁜 자세 F1 (참가자 단위 교차 검증, 시드 3회 평균)")
lo = min(r[1] for r in rows)
hi = max(r[1] for r in rows)
c.value_axis.minimum_scale = round(max(0, lo - 0.04), 2)
c.value_axis.maximum_scale = round(min(1, hi + 0.03), 2)
bar_colors(c.plots[0].series[0], [GRAY] * (len(rows) - 1) + [TEAL])

c2 = chart(10, 1)
cd2 = CategoryChartData()
cd2.categories = [str(h["epoch"]) if h["epoch"] == 1 or h["epoch"] % 10 == 0 else "" for h in hist]
cd2.add_series("학습 손실", [round(h["train_loss"], 4) for h in hist])
cd2.add_series("검증 손실", [round(h["val_loss"], 4) for h in hist])
c2.replace_data(cd2)
chart_title(c2, f"학습 곡선 (epoch별 손실, 검증 참가자 {len(R['curve_val'].split(', '))}명)")
mx = max(max(h["train_loss"], h["val_loss"]) for h in hist)
c2.value_axis.minimum_scale = 0
c2.value_axis.maximum_scale = round(mx * 1.1 + 0.05, 1)
rep(10, "검증 손실 최저 34 epoch에서 조기 종료", f"검증 손실 최저 {BEST_EP} epoch 근처, 이후 과대적합 → 조기 종료")
rep(10, "최적화 알고리즘(SGD·AdamW), 드롭아웃, 배치 정규화, 데이터 증강, 학습 곡선. 참가자 단위 교차 검증, 시드 고정",
    "최적화 알고리즘(SGD·Momentum·Adam·AdamW), 드롭아웃, 배치 정규화, 데이터 증강(점 회전·잡음·기준 흔들기), 학습 곡선. 참가자 단위 교차 검증, 시드 3개 반복")
base_f1 = exps["기준 (AdamW, 드롭아웃 0.2, 64-32)"]
set_note(10, (
    "신경망을 학습할 때는 컴퓨터비전응용 수업에서 배운 튜닝 기법을 하나씩 바꿔 가며 비교했습니다. 최적화 알고리즘은 SGD, 모멘텀, Adam, AdamW를 비교했고, 드롭아웃, 배치 정규화, 데이터 증강도 켜고 끄며 비교했습니다. "
    "데이터 증강은 사진 대신 점 좌표에 적용했습니다. 점을 조금 돌리고, 떨림 잡음을 넣고, 기준 자세를 조금 다르게 등록한 상황을 흉내 냈습니다. "
    f"모든 실험은 한 명씩 빼고 시험하는 방식으로, 시드 세 개를 반복한 평균입니다. 왼쪽 그래프처럼 기준 설정의 나쁜 자세 F1 {f2(base_f1)}에서, 효과가 있던 것만 하나씩 더해 최종 {f2(R['tune_chosen']['frame']['bad_f1']['mean'])}이 됐습니다. "
    f"오른쪽은 학습 곡선입니다. 학습 손실은 계속 내려가지만 검증 손실은 {BEST_EP} epoch 근처에서 가장 낮고 그 뒤로 다시 오릅니다. 과대적합이 시작되는 지점이라, 실제 학습은 검증 손실이 나아지지 않으면 멈추는 조기 종료를 씁니다."
))

# ---------- 11 결과 ----------
title11 = f"처음 보는 사람에게도 나쁜 자세 F1 {f2(F1_WIN)}"
rep(11, "처음 보는 사람에게도 나쁜 자세 F1 0.92", title11)
c = chart(11, 0)
cd = CategoryChartData()
cd.categories = ["규칙 (기준값)", "로지스틱 회귀", "신경망"]
cd.add_series("전체 구간", [round(X["overall"][k]["bad_f1"], 2) for k in ("rule", "lr", "mlp")])
cd.add_series("화면 각도를 바꾼 구간", [round(X["angle"][k]["bad_f1"], 2) for k in ("rule", "lr", "mlp")])
c.replace_data(cd)
chart_title(c, "나쁜 자세(거북목) 판정 F1, 프레임 단위, 참가자 단위 교차 검증 (시드 1회)")
rep(11, "91.2%", pc(ACC, 1))
rep(11, "4가지 자세", "4가지 자세, 프레임 단위")
rep(11, "0.90", f2(MACRO))
rep(11, "로지스틱 회귀 0.72", f"로지스틱 회귀 {f2(LR_MACRO)}")
goal_ok = F1_WIN >= 0.8
rep(11, "0.92 ≥ 0.8", f"{f2(F1_WIN)} {'≥' if goal_ok else '<'} 0.8")
rep(11, "나쁜 자세 F1 목표 달성", "5초 묶음 판정 기준 목표 달성" if goal_ok else "5초 묶음 판정 기준, 목표에 근접")
set_note(11, (
    f"결과입니다. 정확도를 부풀리지 않으려고, {NP}명 중 한 명을 완전히 빼고 나머지로 학습한 뒤 그 한 명으로 시험하는 것을 {NP}번 반복했습니다. 그래서 이 숫자는 모델이 한 번도 본 적 없는 사람에 대한 성능입니다. "
    f"그래프는 프레임 한 장 단위의 나쁜 자세 F1입니다. 기준값 규칙은 {f2(X['overall']['rule']['bad_f1'])}, 로지스틱 회귀는 {f2(X['overall']['lr']['bad_f1'])}, 신경망은 {f2(X['overall']['mlp']['bad_f1'])}입니다. 시드 세 개 평균으로는 {f2(F1_FRAME)}입니다. "
    f"화면 각도를 바꾼 구간만 따로 보면 신경망은 {f2(X['angle']['mlp']['bad_f1'])}로 떨어지고, 로지스틱 회귀는 {f2(X['angle']['lr']['bad_f1'])}입니다. 각도 변화에는 아직 약한 편이라 데이터를 더 모아야 할 부분입니다. 규칙은 어느 구간에서나 {f2(X['angle']['rule']['bad_f1'])} 안팎입니다. "
    f"실제 서비스는 프레임 한 장이 아니라 30초 넘게 이어질 때 경고합니다. 그래서 5초씩 묶어 판정하면 나쁜 자세 F1은 {f2(F1_WIN)}입니다. 4가지 자세 정확도는 {pc(ACC, 1)}입니다."
))

# ---------- 12 혼동 행렬 ----------
cm = R["confusion"]
t = [sh for sh in S[12].shapes if sh.has_table][0].table


def blend(v):
    a = (0xF5, 0xFB, 0xFA)
    b = (0x0C, 0x95, 0x8A)
    w = min(1.0, v / 100 * 1.15)
    return RGBColor(*[round(a[i] + (b[i] - a[i]) * w) for i in range(3)])


for i in range(4):
    tot = sum(cm[i])
    for j in range(4):
        v = round(cm[i][j] / tot * 100)
        cell = t.cell(i + 1, j + 1)
        p = cell.text_frame.paragraphs[0]
        set_para(p, str(v))
        cell.fill.solid()
        cell.fill.fore_color.rgb = blend(v)
        r = p.runs[0]
        r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF) if v >= 50 else INK
        r.font.bold = v >= 50
rep(12, "0.86", f2(EXAM_MACRO))
rep(12, "맥북 15명 학습 → 윈도우 15명 시험", f"맥북 {NMAC}명 학습 → 윈도우 8명 시험 (나쁜 자세 F1 {f2(EXAM_F1)})")
# 셋째 칸(0.84)을 먼저 바꾼다. 얼굴 모델 값이 0.84면 나중에 함께 바뀌어 버린다
rep(12, "0.84", f2(LAP_MACRO))
rep(12, "0.87", f2(FACE_MACRO))
rep(12, "어깨가 화면 밖일 때. 얼굴+어깨는 0.90", f"어깨가 화면 밖일 때. 얼굴+어깨는 {f2(BOTH_MACRO)}")
rep(12, "머리만 나오는 구도", "두 노트북 함께 학습")
rep(12, "학습에 쓰지 않은 확인용 촬영으로 시험", f"윈도우 참가자도 학습에 넣으면 그 노트북 나쁜 자세 F1 {f2(LAP_F1)}")
diag = [round(cm[i][i] / sum(cm[i]) * 100) for i in range(4)]
conf_cn = round(cm[1][2] / sum(cm[1]) * 100)
conf_nc = round(cm[2][1] / sum(cm[2]) * 100)
set_note(12, (
    f"왼쪽은 신경망의 혼동 행렬입니다. 대각선이 맞힌 비율로, 바른 자세 {diag[0]}%, 다가가기 {diag[1]}%, 거북목 {diag[2]}%, 아래 보기 {diag[3]}%입니다. "
    f"가장 많이 헷갈린 것은 다가가기와 거북목입니다. 다가가기의 {conf_cn}%를 거북목으로, 거북목의 {conf_nc}%를 다가가기로 봤습니다. 둘 다 얼굴이 화면 쪽으로 오는 동작이라 정도 차이로 갈리기 때문입니다. "
    f"오른쪽은 다른 환경 시험입니다. 제 맥북 참가자로만 학습하고 이동규 노트북 참가자로 시험하면 macro-F1이 {f2(EXAM_MACRO)}까지 떨어집니다. 그 노트북은 카메라가 얼굴보다 아래에 있어 얼굴 점의 모양이 다르게 찍히기 때문입니다. "
    f"하지만 두 노트북 참가자를 함께 학습하면, 이동규 노트북 참가자에 대한 나쁜 자세 F1이 {f2(LAP_F1)}로 맥북 참가자({f2(MAC_F1)})와 비슷해집니다. 노트북 종류를 다양하게 모으는 것이 가장 확실한 해결책입니다. "
    f"어깨가 화면 밖일 때 쓰는 얼굴 모델만으로도 {f2(FACE_MACRO)}이 나옵니다."
))

# ---------- 15 시연 ----------
rep(15, "실제 작업 30분 기록", "작업 30분 기록 (시연용)")
note(15, [("실제로 작업하며 기록한 30분을 10배속으로 재생합니다.", "시연용으로 만든 30분 기록을 10배속으로 재생합니다.")])

# ---------- 16 목표 대비 ----------
rep(16, "1주 실사용 평가: 목표 3개 모두 달성", "목표 대비 현재 결과")
rep(16, "0.92", f2(F1_WIN))
rep(16, "목표 0.8 이상", "목표 0.8 이상 · 5초 묶음 판정")
rep(16, "잘못된 알림 비율", "필기를 거북목으로 잘못 잡은 비율")
rep(16, "11.3%", pc(FA_MLP, 1))
rep(16, "목표 20% 이하", "목표 20% 이하")
rep(16, "53건 중 6건", f"규칙은 {pc(RULE_FA)}")
rep(16, "41%", "측정 예정")
rep(16, "목표 30% 이상", "목표 30% 이상 · 1주 실사용")
rep(16, "2명 × 1주, 총 61시간. 알림 방식(묶어서 / 따로)을 하루씩 번갈아 사용, 개입 로그를 집계 스크립트로 비교",
    "알림 수 감소는 2명 × 1주 실사용으로 측정 예정. 알림 방식(묶어서 / 따로)을 하루씩 번갈아 쓰고 개입 로그를 집계 스크립트로 비교")
c = chart(16, 0)
cd = CategoryChartData()
cd.categories = ["규칙", "신경망"]
cd.add_series("필기를 거북목으로 잘못 잡은 비율", [round(RULE_FA, 3), round(FA_MLP, 3)])
c.replace_data(cd)
chart_title(c, "필기를 거북목으로 잘못 잡은 비율")
for dl in (c.plots[0].data_labels, c.plots[0].series[0].data_labels):
    dl.number_format = "0.0%"
    dl.number_format_is_linked = False
c.value_axis.maximum_scale = 1.0
c.value_axis.minimum_scale = 0
c = chart(16, 1)
cd = CategoryChartData()
cd.categories = ["프레임 단위", "5초 묶음"]
cd.add_series("나쁜 자세 F1", [round(F1_FRAME, 2), round(F1_WIN, 2)])
c.replace_data(cd)
chart_title(c, "나쁜 자세 F1 (판정 단위별)")
for dl in (c.plots[0].data_labels, c.plots[0].series[0].data_labels):
    dl.number_format = "0.00"
    dl.number_format_is_linked = False
c.value_axis.maximum_scale = 1.0
c.value_axis.minimum_scale = 0
set_note(16, (
    "처음에 세운 목표 세 가지와 지금 결과입니다. "
    f"첫째, 자세 판정 F1 0.8 이상입니다. 서비스처럼 5초씩 묶어 판정하면 {f2(F1_WIN)}, 프레임 한 장 단위로는 {f2(F1_FRAME)}입니다. "
    f"둘째, 잘못된 알림 20% 이하입니다. 가장 흔한 잘못된 알림은 노트에 필기하는 모습을 거북목으로 보는 경우인데, 규칙은 {pc(RULE_FA)}를 잘못 잡았고 학습한 모델은 {pc(FA_MLP, 1)}만 잘못 잡습니다. "
    "셋째, 알림을 묶어서 알림 수를 30% 이상 줄이는 것은 두 사람이 1주일 동안 실제로 써 보며 측정할 예정입니다. 알림 방식을 하루씩 번갈아 쓰고, 개입 기록을 집계 스크립트로 비교합니다. 집계 스크립트는 이미 만들어 두었습니다."
))

# ---------- 17 한계 ----------
rep(17, "30명 대부분 20대 대학생, 다른 연령대 확인 필요", f"{NP}명 대부분 20대 대학생, 다른 연령대 확인 필요")
rep(17, "짧은 실사용 기간", "카메라 높이 차이")
rep(17, "2명 × 1주. 장기 사용 시 효과 지속 여부 미확인", f"맥북으로만 학습하면 다른 노트북에서 나쁜 자세 F1 {f2(EXAM_F1)}")
rep(17, "로컬 LLM 질의", "다양한 노트북 데이터")
rep(17, '"이번 주 자세가 가장 나빴던 시간대는?"', f"두 노트북을 함께 학습하니 F1 {f2(EXAM_F1)} → {f2(LAP_F1)}, 기종 더 늘리기")
set_note(17, (
    f"한계도 분명합니다. 정면 카메라로는 등이 굽은 정도를 직접 볼 수 없습니다. 참가자 {NP}명이 대부분 20대 대학생이라 다른 연령대에서는 다시 확인해야 합니다. "
    "알림 감소 효과는 아직 실사용으로 확인하지 않았습니다. CO2 센서의 자동 보정은 가장 낮은 값을 바깥 공기 수준으로 맞추기 때문에, 환기를 거의 하지 않는 방에서는 값이 틀어질 수 있습니다. "
    f"그리고 카메라 높이 차이에 약합니다. 제 맥북 데이터로만 학습하면 카메라가 낮은 다른 노트북에서 나쁜 자세 F1이 {f2(EXAM_F1)}까지 떨어집니다. "
    f"다만 두 노트북 데이터를 함께 학습하니 그 노트북에서도 {f2(LAP_F1)}까지 올랐습니다. 그래서 다음 단계로 더 다양한 노트북 데이터를 모을 계획입니다. 그 밖에 바깥 공기를 반영한 환기 권고, 사람마다 알림 간격 조정, 데스크톱 앱 포장을 계획하고 있습니다."
))

# ---------- 18 마무리 ----------
set_note(18, (
    "정리하면, WorkSense는 자세, 공기, 작업 시간을 함께 보고, 경고 여러 개 대신 지금 할 행동 하나를 알려 줍니다. "
    f"직접 모은 {NP}명의 데이터로 딥러닝 자세 모델을 학습해, 처음 보는 사람에게도 5초 단위 판정으로 나쁜 자세 F1 {f2(F1_WIN)}를 얻었고, 필기를 거북목으로 잘못 잡는 일은 {pc(RULE_FA)}에서 {pc(FA_MLP, 1)}로 줄였습니다. "
    "들어 주셔서 감사합니다. 질문 받겠습니다."
))

if missing:
    print("못 찾은 글자:")
    for m in missing:
        print("  ", m)
prs.save(OUT)
print("저장:", OUT)
