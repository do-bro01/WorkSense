"""05_WorkSense_20분버전.pptx → 05_WorkSense.pptx (7분 버전: 본편 12장 + 부록).

본편은 20분 버전의 장을 그대로 쓰고 발표자 메모만 짧게 바꾼다. 나머지 장은 감사합니다 뒤 부록으로 옮긴다.

2026-11-24 03:23 이후 05_WorkSense.pptx는 사용자가 사진·애니메이션을 넣은 원본이다. 이 스크립트로 다시 만들면 그것이 사라지므로 쓰지 않는다 (README 참고).
"""
import json
from pathlib import Path

from pptx import Presentation

ROOT = Path(__file__).resolve().parents[4]
SRC = ROOT / "docs/presentation/학술회/05_WorkSense_20분버전.pptx"
OUT = ROOT / "docs/presentation/학술회/05_WorkSense.pptx"
R = json.loads((ROOT / "docs/figures/model/results.json").read_text())
X = json.loads((ROOT / "docs/figures/model/extra.json").read_text())

MAIN = [1, 2, 4, 5, 7, 8, 9, 10, 11, 14, 17, 18]
APPENDIX = [3, 6, 12, 13, 16, 15]

NP = R["participants"]
NMAC = NP - 8
F1_FRAME = R["full"]["frame"]["bad_f1"]["mean"]
F1_WIN = R["full"]["window"]["bad_f1"]["mean"]
FA = R["full"]["frame"]["looking_down_false_alarm"]["mean"]
RULE_F1 = X["overall"]["rule"]["bad_f1"]
RULE_FA = X["overall"]["rule"]["looking_down_false_alarm"]
EXAM_F1 = R["exam"]["chosen"]["mlp"]["frame"]["bad_f1"]["mean"]
LAP_F1 = X["device"]["laptop"]["bad_f1"]
hist = R["curve"]["chosen"]
BEST_EP = min(hist, key=lambda h: h["val_loss"])["epoch"]
C = R["chosen"]
OPT = {"sgd": "SGD", "momentum": "모멘텀", "adam": "Adam", "adamw": "AdamW"}[C["optimizer"]]
extras = [f"드롭아웃 {C['dropout']:g}"]
if C["batchnorm"]:
    extras.append("배치 정규화")
aug = C["augment"]
if any(aug.get(k, 0) for k in ("rotate_deg", "ratio_sd", "pitch_sd", "point_sd")):
    extras.append("데이터 증강")
CHOSEN = f"{OPT}에 " + ", ".join(extras)


def f2(v):
    return f"{v:.2f}"


def pc(v, d=0):
    return f"{v * 100:.{d}f}%"


NOTES = {
    1: "안녕하세요, 인공지능전공 김도형입니다. 노트북 앞에서 오래 일하는 사람을 위한 개인 작업환경 관리 시스템, WorkSense를 소개하겠습니다. 화면이 실제 메인 화면입니다.",
    2: "자세 교정 앱, 공기질 측정기, 휴식 타이머를 같이 쓰면 경고가 따로따로 오고, 무엇부터 할지는 사용자 몫입니다. WorkSense는 자세, 실내 공기, 작업 시간을 함께 보고, 나쁜 자세에 CO2까지 높으면 '일어나서 창문을 열고 5분 쉬세요' 한 문장만 보냅니다. 이 행동 하나로 세 문제가 같이 풀리기 때문입니다.",
    4: "구조입니다. ESP32 센서가 CO2, 온습도, 조도를 10초마다 노트북 서버로 보내고, 웹캠 자세 분석은 딥러닝으로 자세를 판정해 숫자만 보냅니다. 서버가 상태를 판정하면 Context Engine이 지금 할 행동 하나를 골라 대시보드와 알림으로 알려 줍니다. 영상은 저장하지 않습니다.",
    5: "실제 하드웨어입니다. 빵판에 ESP32와 CO2 센서 SCD4x, 온습도 센서 SHT31, 조도 센서 BH1750을 연결했습니다. 세 센서가 I2C 선 두 가닥을 같이 쓰고, 휴대폰 핫스팟을 거쳐 노트북 서버로 보냅니다.",
    7: "처음에는 머리가 기준보다 내려가면 나쁜 자세로 보는 규칙을 썼습니다. 그런데 화면을 조금만 젖혀도 오판했고, 필기와 거북목을 구별하지 못했습니다. 그래서 자세를 네 가지로 나누고 딥러닝 모델로 판정했습니다.",
    8: f"학습 데이터는 직접 모았습니다. 대시보드의 수집 화면 안내만 따라 하면 한 사람이 8분 안에 혼자 끝냅니다. 맥북 {NMAC}명, 윈도우 노트북 8명, 모두 {NP}명을 찍었고, 같은 자세를 화면 각도와 노트북 높이를 바꿔 가며 찍었습니다. 영상 없이 점 좌표만 저장했습니다.",
    9: f"딥러닝은 두 단계입니다. 구글이 대량 데이터로 학습한 MediaPipe가 얼굴과 몸의 점을 찾고, 그 점 좌표와 기준 자세 대비 값을 저희가 직접 학습한 신경망이 받아 자세 네 가지의 확률을 냅니다. 사전학습 모델 위에 작은 분류기를 학습하는 전이학습 방식이라 {NP}명 데이터로도 학습할 수 있었습니다.",
    10: f"학습에는 컴퓨터비전응용 수업에서 배운 기법을 적용했습니다. SGD, 모멘텀, Adam, AdamW와 드롭아웃, 배치 정규화, 데이터 증강을 하나씩 바꿔 가며, 한 명씩 빼고 시험하는 방식으로 시드 세 번씩 비교했습니다. 가장 좋았던 설정은 {CHOSEN}입니다. 오른쪽 학습 곡선에서 {BEST_EP} epoch 근처부터 검증 손실이 다시 오르는 과대적합을 확인하고 조기 종료를 썼습니다.",
    11: f"결과입니다. 한 명을 완전히 빼고 나머지로 학습해 그 사람으로 시험하는 것을 {NP}번 반복했습니다. 사람이 정한 규칙은 나쁜 자세 F1이 {f2(RULE_F1)}였지만, 학습한 신경망은 프레임 단위 {f2(F1_FRAME)}, 서비스처럼 5초씩 묶어 판정하면 {f2(F1_WIN)}입니다. 노트 필기를 거북목으로 잘못 잡는 비율은 {pc(RULE_FA)}에서 {pc(FA, 1)}로 줄었습니다.",
    14: "실제 대시보드입니다. 맨 위에 지금 할 행동 하나가 크게 나오고, 아래에 환경, 자세, 작업 시간 카드가 있습니다. 권고는 우선순위 규칙으로 하나만 고르고, 한 번 알리면 10분 동안 다른 알림을 보내지 않아 알림이 쌓이지 않습니다.",
    17: f"한계도 있습니다. 정면 카메라라 등 굽음은 직접 볼 수 없고, 맥북 데이터로만 학습하면 카메라가 낮은 다른 노트북에서 나쁜 자세 F1이 {f2(EXAM_F1)}까지 떨어집니다. 두 노트북을 함께 학습하니 {f2(LAP_F1)}까지 올라서, 다음 단계로 더 다양한 노트북 데이터를 모으고 1주 실사용으로 알림 감소 효과를 확인하겠습니다.",
    18: "들어 주셔서 감사합니다. 질문 받겠습니다.",
}

prs = Presentation(SRC)
slides = list(prs.slides)


def set_para(p, text):
    runs = p.runs
    runs[0].text = text
    for r in runs[1:]:
        r._r.getparent().remove(r._r)


def set_note(slide, text):
    tf = slide.notes_slide.notes_text_frame
    ps = tf.paragraphs
    set_para(ps[0], text)
    for p in ps[1:]:
        p._p.getparent().remove(p._p)


def rep(slide, old, new):
    hit = 0
    for sh in slide.shapes:
        if sh.has_text_frame:
            for p in sh.text_frame.paragraphs:
                if p.text == old and p.runs:
                    set_para(p, new)
                    hit += 1
    assert hit, (old,)


# 11장: macro-F1 카드 → 필기 오경보 카드 (16장 내용을 흡수)
s11 = slides[10]
rep(s11, "신경망 macro-F1", "필기를 거북목으로 잘못 잡은 비율")
rep(s11, f"{R['full']['frame']['macro_f1']['mean']:.2f}", pc(FA, 1))
rep(s11, f"로지스틱 회귀 {X['overall']['lr']['macro_f1']:.2f}", f"규칙은 {pc(RULE_FA)}")

for n, text in NOTES.items():
    set_note(slides[n - 1], text)

for n in APPENDIX:
    s = slides[n - 1]
    for sh in s.shapes:
        if sh.is_placeholder and sh.has_text_frame and sh.top < 2_000_000 and sh.text_frame.text.strip():
            p = sh.text_frame.paragraphs[0]
            p.runs[0].text = "부록 · " + p.runs[0].text
            break
    else:
        raise SystemExit(f"{n}장 제목을 못 찾음")

# ---- 사용자가 PowerPoint에서 직접 고친 것 (2026-11-24 03:01, 7분 버전) ----
from pptx.util import Emu
PXE = 12192000 / 1333
cover = slides[0]
big = cover.shapes.add_picture(str(ROOT / "docs/figures/engine_network_권고.png"), Emu(round(994 * PXE)), Emu(round(2 * PXE)), Emu(round(238 * PXE)), Emu(round(238 * PXE)))  # 03:17에 위치 조정
big.name = "engine-network"
cover.shapes._spTree.remove(big._element)
cover.shapes._spTree.insert(2, big._element)  # 사용자 파일처럼 다른 도형 뒤(맨 아래쪽)에
rep(slides[1], "경고 3개 대신 행동 1개", "3가지 경고를 하나로")
for sh in slides[4].shapes:
    if sh.has_text_frame and sh.text_frame.text.startswith("빵판에 ESP32와 센서 연결"):
        sh.width = Emu(round(504 * PXE))
# 2026-11-24 03:17: 표지 제목·부제 폭, 학습 기법 장 제목·문구
for sh in cover.shapes:
    if sh.has_text_frame and sh.text_frame.text in ("개인 작업환경 관리 시스템", "자세·실내 공기·작업 시간을 결합한 행동 권고"):
        sh.width = Emu(round(1137 * PXE))
s10 = slides[9]
rep(s10, "컴퓨터비전응용에서 배운 딥러닝 학습 기법 비교", "딥러닝 학습 기법 비교")
for sh in s10.shapes:
    if sh.has_text_frame:
        t = sh.text_frame.text
        if t.startswith("검증 손실 최저") and "과대적합" in t:
            set_para(sh.text_frame.paragraphs[0], t.replace("과대적합", "과적합"))
        elif t.startswith("최적화 알고리즘("):
            sh.width = Emu(round(1165 * PXE))

lst = prs.slides._sldIdLst
ids = list(lst)
for el in ids:
    lst.remove(el)
for n in MAIN + APPENDIX:
    lst.append(ids[n - 1])
assert len(lst) == 18
prs.save(OUT)
print("저장:", OUT)
