"""학습한 자세 모델 실행 (설계 4.5). onnxruntime만 쓴다 (torch는 학습에만 필요).

    posture/model/posture_face.onnx            얼굴 모델
    posture/model/posture_face_shoulder.onnx   얼굴+어깨 모델 (없을 수 있다)
    posture/model/meta.json                    클래스, 입력 버전·길이

파일이 없거나, 입력 버전·길이가 지금 코드와 다르거나, 열리지 않으면 경고 한 줄을 출력하고 None을 돌려준다.
그러면 자세 분석은 모델 없이 지금처럼 특징값만 보내고, 서버는 규칙으로 판정한다.
"""

import json
from pathlib import Path

import numpy as np

from posture.features import AbsoluteFeatures, Landmarks
from posture.model_input import FACE_INPUT_LEN, INPUT_VERSION, SHOULDER_INPUT_LEN, face_input, shoulder_input
from posture.poses import CLASSES

MODEL_DIR = Path(__file__).parent / "model"
FILES = {"face": "posture_face.onnx", "face_shoulder": "posture_face_shoulder.onnx"}
LENGTHS = {"face": FACE_INPUT_LEN, "face_shoulder": SHOULDER_INPUT_LEN}
TAG = "model"


class PostureClassifier:
    def __init__(self, sessions: dict, classes: list[str]):
        self._sessions = sessions
        self.classes = classes

    @classmethod
    def load(cls, model_dir: Path = MODEL_DIR) -> "PostureClassifier | None":
        meta_path = Path(model_dir) / "meta.json"
        if not meta_path.exists():
            print(f"[{TAG}] 학습한 자세 모델이 없어 규칙으로 판정합니다 ({model_dir}).")
            return None
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"[{TAG}] meta.json을 읽지 못해 규칙으로 판정합니다: {exc}")
            return None
        if meta.get("input_version") != INPUT_VERSION:
            print(f"[{TAG}] 모델 입력 버전({meta.get('input_version')})이 코드({INPUT_VERSION})와 달라 규칙으로 판정합니다. 다시 학습하세요.")
            return None
        if list(meta.get("classes", [])) != list(CLASSES):
            print(f"[{TAG}] 모델의 자세 종류가 코드와 달라 규칙으로 판정합니다.")
            return None
        inputs = meta.get("inputs", {})
        if "face" not in inputs or any(LENGTHS.get(k) != v for k, v in inputs.items()):
            print(f"[{TAG}] 모델 입력 길이가 코드와 달라 규칙으로 판정합니다. 다시 학습하세요.")
            return None
        import onnxruntime as ort

        sessions = {}
        for name in inputs:
            path = Path(model_dir) / FILES[name]
            if not path.exists():
                print(f"[{TAG}] {path.name}이 없어 규칙으로 판정합니다.")
                return None
            try:
                # 경로 대신 파일 내용을 넘긴다 (윈도우 한글 경로)
                sessions[name] = ort.InferenceSession(path.read_bytes(), providers=["CPUExecutionProvider"])
            except Exception as exc:  # onnxruntime은 여러 종류의 예외를 낸다
                print(f"[{TAG}] {path.name}을 열지 못해 규칙으로 판정합니다: {exc}")
                return None
            # meta.json만 새것이고 ONNX는 예전 것일 수 있다. 실제 입력 크기도 확인한다
            width = sessions[name].get_inputs()[0].shape[-1]
            if width != LENGTHS[name]:
                print(f"[{TAG}] {path.name}의 입력 길이({width})가 코드({LENGTHS[name]})와 달라 규칙으로 판정합니다. 다시 학습하세요.")
                return None
        names = " + ".join("얼굴+어깨" if n == "face_shoulder" else "얼굴" for n in sessions)
        print(f"[{TAG}] 학습한 자세 모델({names})로 판정합니다. 참가자 {meta.get('participants', '?')}명, 학습 {meta.get('trained_at', '?')}")
        return cls(sessions, list(CLASSES))

    def predict(self, name: str, x: np.ndarray) -> dict[str, float]:
        probs = self._sessions[name].run(None, {"x": x.reshape(1, -1).astype(np.float32)})[0][0]
        return {c: float(p) for c, p in zip(self.classes, probs)}

    def classify(self, lm: Landmarks, current: AbsoluteFeatures, base: AbsoluteFeatures) -> tuple[str, dict[str, float]] | None:
        """어깨가 보이고 얼굴+어깨 모델이 있으면 그 모델, 아니면 얼굴 모델. 입력을 못 만들면 None."""
        if "face_shoulder" in self._sessions:
            x = shoulder_input(lm, current, base)
            if x is not None:
                return "face_shoulder", self.predict("face_shoulder", x)
        x = face_input(lm, current, base)
        if x is None:
            return None
        return "face", self.predict("face", x)
