"""05_WorkSense_수치출처.md를 results.json, extra.json으로 다시 쓴다."""
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
R = json.loads((ROOT / "docs/figures/model/results.json").read_text())
X = json.loads((ROOT / "docs/figures/model/extra.json").read_text())
TESTS = int(sys.argv[1])
NP = R["participants"]
NMAC = NP - 8
NEXCL = sum(1 for _ in (ROOT / "data/excluded").rglob("*.jsonl.gz"))


def f2(v):
    return f"{v:.2f}"


def pm(d):
    return f"{d['mean'] * 100:.1f} ± {d['std'] * 100:.1f}%"


full_f, full_w = R["full"]["frame"], R["full"]["window"]
exps = {e["name"]: e["scores"]["frame"]["bad_f1"]["mean"] for e in R["experiments"]}
hist = R["curve"]["chosen"]
best_ep = min(hist, key=lambda h: h["val_loss"])["epoch"]
cm = R["confusion"]
diag = " / ".join(str(round(cm[i][i] / sum(cm[i]) * 100)) for i in range(4))
ex = R["exam"]["chosen"]["mlp"]["frame"]
ie = R["input_exp"]["exam"]["frame"]
tech = ", ".join(f"{k} {f2(v)}" for k, v in (
    ("SGD", exps["SGD"]), ("Momentum", exps["SGD+Momentum"]), ("Adam", exps["Adam"]),
    ("AdamW", exps["기준 (AdamW, 드롭아웃 0.2, 64-32)"]), ("드롭아웃 0.5", exps["드롭아웃 0.5"]),
    ("배치 정규화", exps["배치 정규화"]), ("증강", exps["증강: 셋 다"]), ("최종", R["tune_chosen"]["frame"]["bad_f1"]["mean"])))

doc = f"""# 05_WorkSense 숫자 출처

[05_WorkSense.pptx](05_WorkSense.pptx)에 들어간 숫자가 어디서 나왔는지 적은 표다 ({date.today().isoformat()}). 11/18 학술회 자료(`WorkSense_김도형.pptx`)의 가정값은 모두 아래 실측값으로 바꿨다. 같은 숫자가 발표자 메모와 [대본](05_WorkSense_대본.md)에도 있다.

## 실측값

| 장 | 항목 | 값 | 출처 |
| --- | --- | --- | --- |
| 3, 8, 17 | 참가자 | {NP}명 (김도형 맥 {NMAC}명, 이동규 노트북 8명) | `data/dataset/` P1~P{NP} |
| 8 | 학습 프레임 | {R['frames']:,} (지시와 다르게 찍힌 {NEXCL}구간 제외) | [자세모델_평가.md](../../specs/자세모델_평가.md) |
| 3, 11, 16, 18 | 나쁜 자세 F1, 5초 묶음 | {f2(full_w['bad_f1']['mean'])} ({pm(full_w['bad_f1'])}) | [자세모델_실험.md](../../specs/자세모델_실험.md) 3절, 시드 3개 평균 |
| 16 | 나쁜 자세 F1, 프레임 단위 | {f2(full_f['bad_f1']['mean'])} ({pm(full_f['bad_f1'])}) | 자세모델_실험.md 3절 |
| 11 | 신경망 4가지 정확도, macro-F1 | {full_f['accuracy']['mean'] * 100:.1f}%, {f2(full_f['macro_f1']['mean'])} | 자세모델_실험.md 3절 |
| 3, 11 | 규칙 나쁜 자세 F1 | {f2(X['overall']['rule']['bad_f1'])} | [자세모델_추가평가.md](../../specs/자세모델_추가평가.md) |
| 11 | 로지스틱 회귀 macro-F1 | {f2(X['overall']['lr']['macro_f1'])} | 자세모델_추가평가.md |
| 11 그래프 | 전체 / 화면 각도 바꾼 구간 F1 (규칙, 로지스틱 회귀, 신경망) | {f2(X['overall']['rule']['bad_f1'])}/{f2(X['angle']['rule']['bad_f1'])}, {f2(X['overall']['lr']['bad_f1'])}/{f2(X['angle']['lr']['bad_f1'])}, {f2(X['overall']['mlp']['bad_f1'])}/{f2(X['angle']['mlp']['bad_f1'])} | 자세모델_추가평가.md (시드 1회) |
| 3, 16, 18 | 필기(아래 보기)를 거북목으로 잘못 잡은 비율 | 규칙 {X['overall']['rule']['looking_down_false_alarm'] * 100:.0f}% → 신경망 {full_f['looking_down_false_alarm']['mean'] * 100:.1f}% | 규칙: 추가평가, 신경망: 실험 3절 |
| 10 그래프 | 기법별 나쁜 자세 F1 | {tech} | 자세모델_실험.md 1절 |
| 10 그래프 | 학습 곡선, 검증 손실 최저 epoch | {best_ep} | `docs/figures/model/results.json`의 curve.chosen |
| 12 | 혼동 행렬 | 대각선 {diag} | 자세모델_실험.md 3절 (시드 3개 합) |
| 12, 17 | 맥으로만 학습 → 다른 노트북 | macro-F1 {f2(ex['macro_f1']['mean'])}, 나쁜 자세 F1 {f2(ex['bad_f1']['mean'])} | 자세모델_실험.md 2절 |
| 12, 17 | 두 노트북 함께 학습했을 때 이동규 노트북 참가자 | macro-F1 {f2(X['device']['laptop']['macro_f1'])}, 나쁜 자세 F1 {f2(X['device']['laptop']['bad_f1'])} (김도형 맥 참가자 F1 {f2(X['device']['mac']['bad_f1'])}) | 자세모델_추가평가.md 노트북별 |
| 보고서만 | 기준 자세 점 빼기 입력 (실험) | 다른 노트북 나쁜 자세 F1 {f2(ie['bad_f1']['mean'])} (지금 입력 {f2(ex['bad_f1']['mean'])}). 19명 때는 나아졌지만 20명에서는 나빠져 발표에서 뺐다 | 자세모델_실험.md 6절 |
| 12 | 얼굴 모델만 / 얼굴+어깨 (어깨 보이는 프레임) | macro-F1 {f2(X['face_only_on_shoulder_frames']['macro_f1'])} / {f2(X['face_shoulder_on_shoulder_frames']['macro_f1'])} | 자세모델_추가평가.md |
| 4 | 자동 테스트 | {TESTS}개 | `uv run pytest -q` ({date.today().isoformat()}, 모두 통과) |
| 4, 5 | ESP32 전송 주기 | 10초 | `esp32/include/config.h`의 `MEASURE_INTERVAL_MS` |
| 3, 4, 5, 15 | 센서 3종 | CO2 SCD40·SCD41 (I2C 0x62), 온습도 SHT31 (0x44), 조도 BH1750 (0x23) | PR #42 (2026-11-20 MH-Z19C에서 변경), `esp32/README.md` 확인 기록 |
| 6 메모 | 창문 닫은 방의 CO2 | 약 1,900ppm (1,839~2,017) | `data/worksense.db` sensor_readings, esp32-01, 2026-11-20 12분 |

다시 만들기: `uv run --group posture --group train python -m posture.tune` → `python -m posture.train --config docs/figures/model/results.json` → `python scripts/posture_eval_extra.py`.

## 아직 측정하지 않은 것 (슬라이드에 "예정"·"예시"로 표시)

| 장 | 항목 | 지금 표시 | 측정 방법 |
| --- | --- | --- | --- |
| 6 | CO2 그래프 | "가상의 값" 예시 곡선 | 창문을 닫고 1시간 넘게 작업한 뒤 열어서 기록 → `scripts/export_recording.py`로 내보내 교체 (지금 실측은 12분뿐) |
| 16, 17 | 알림 수 감소 (목표 30%) | "측정 예정" | 2명 × 1주, 알림 방식을 하루씩 번갈아 사용 → `uv run python scripts/evaluation_report.py` |
| 2, 1 | 대시보드 카드 값 (CO2 1,450 등) | 예시 상황 | 바꾸지 않아도 됨 (문제 상황을 보여 주는 그림) |
| 15 | 기록 재생 시연 | 시연용 시나리오 (`--demo`) | 실제 작업 기록으로 바꾸려면 `export_recording.py`로 내보내 `--replay` |

## 11/18 자료에서 빠진 것

- "머리만 나오는 구도 0.84": 머리만 나오는 확인용 촬영을 하지 않아서 뺐다. 12장 셋째 칸은 "두 노트북 함께 학습"으로 바꿨다.
- "화면 각도 바꾼 구간에서도 신경망 0.90": 실제로는 신경망이 {f2(X['angle']['mlp']['bad_f1'])}로 떨어진다. 11장 그래프와 메모를 실측대로 바꿨다.
- 17장 다음 단계의 "로컬 LLM 질의"는 "다양한 노트북 데이터"로, 한계의 "짧은 실사용 기간"은 "카메라 높이 차이"로 바꿨다 (실사용 평가 전이라는 점은 16장에 있다). 필요하면 되돌린다.
- 1장 표지는 경고 문구 칸 대신 메인 화면 모형으로 바꿨다. "지금 상태" 칸의 판단 엔진 그림은 평소 상태(초록 점만)로, 실제 대시보드의 "판정 안정" 화면에서 캡처했다 (`docs/figures/engine_network_정상.png`). 7분 버전 오른쪽 위의 큰 그림은 사용자가 직접 넣은 것으로 원래 그림 그대로다.
- 5장 CO2 센서는 MH-Z19C(UART, 5V)에서 실제로 쓴 SCD40·SCD41(I2C 0x62, 3.3V)로 고쳤다. 5장 사진은 11/18에 찍어 SCD 모듈이 없을 수 있다.
"""
(ROOT / "docs/presentation/학술회/05_WorkSense_수치출처.md").write_text(doc, encoding="utf-8")
print("저장")
