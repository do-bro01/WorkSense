"""웹캠 열기·읽기·닫기. OS별 카메라 처리는 이 모듈에만 둔다 (docs/specs/자세분석_프로세스.md 5장).

계속 켜기는 열어 둔 채 읽고, 가끔 켜기는 간격마다 열고 닫는다. 언제 열고 닫을지는 `posture/__main__.py`가 정한다.
프레임은 읽어서 넘기기만 하고 어디에도 저장하지 않는다.
"""

import sys

import cv2
import numpy as np

# 윈도우는 백엔드에 따라 여는 속도와 동작이 다르다. 앞에서부터 시도해 처음 열리는 것을 쓴다.
if sys.platform == "win32":
    BACKENDS = [("MSMF", cv2.CAP_MSMF), ("DSHOW", cv2.CAP_DSHOW)]
elif sys.platform == "darwin":
    BACKENDS = [("AVFOUNDATION", cv2.CAP_AVFOUNDATION)]
else:
    BACKENDS = [("ANY", cv2.CAP_ANY)]


# 밝기 평균(0~255)이 이보다 낮으면 검은 화면으로 본다. M1에서 가림막을 닫았을 때 0.1~0.2였다
BLACK_FRAME_MEAN = 2.0
BLOCKED_HINT = "화면이 검게만 들어옵니다. 카메라 가림막, 카메라 끄기 키, OS 카메라 권한을 확인하세요."


class CameraUnavailable(RuntimeError):
    """카메라가 없거나 다른 앱이 쓰고 있다."""


class Camera:
    def __init__(self, index: int = 0, backend: str | None = None):
        self.index = index
        self.backends = [b for b in BACKENDS if backend is None or b[0] == backend.upper()]
        if not self.backends:
            raise ValueError(f"이 OS에서 쓸 수 없는 백엔드: {backend}")
        self.backend_name: str | None = None
        self._cap: cv2.VideoCapture | None = None

    def open(self) -> None:
        for name, api in self.backends:
            cap = cv2.VideoCapture(self.index, api)
            # 열렸다고 나와도 프레임이 안 나오는 경우가 있어 한 장 읽어 본다
            if cap.isOpened() and cap.read()[0]:
                self._cap, self.backend_name = cap, name
                return
            cap.release()
        tried = ", ".join(name for name, _ in self.backends)
        message = f"카메라 {self.index}번을 열 수 없습니다 (시도: {tried}). 다른 앱이 쓰고 있는지 확인하세요."
        if sys.platform == "darwin":
            # 맥은 권한이 없으면 열기에 실패한다. 권한은 Python이 아니라 실행한 앱(터미널, VS Code)에 준다
            message += (
                "\n맥이면 카메라 권한을 확인하세요: 시스템 설정 → 개인정보 보호 및 보안 → 카메라 → "
                "실행한 앱(터미널 또는 VS Code)을 켠 뒤, 그 앱을 다시 실행합니다."
            )
        raise CameraUnavailable(message)

    @property
    def is_open(self) -> bool:
        return self._cap is not None

    def looks_blocked(self, frame: np.ndarray) -> bool:
        """프레임이 거의 완전히 검으면 가림막·카메라 끄기 키를 의심한다. 윈도우는 이때도 열기에 성공한다."""
        return float(frame.mean()) < BLACK_FRAME_MEAN

    def read(self) -> np.ndarray | None:
        if self._cap is None:
            return None
        ok, frame = self._cap.read()
        return frame if ok else None

    def close(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    def __enter__(self) -> "Camera":
        self.open()
        return self

    def __exit__(self, *exc) -> None:
        self.close()
