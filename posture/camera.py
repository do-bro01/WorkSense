"""웹캠 열기·읽기·닫기. OS별 카메라 처리는 이 모듈에만 둔다 (docs/specs/자세분석_프로세스.md 5장).

M1은 계속 켜기만 쓴다. 가끔 켜기와 열기 실패 재시도는 M3에서 추가한다.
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
        raise CameraUnavailable(f"카메라 {self.index}번을 열 수 없습니다 (시도: {tried}). 다른 앱이 쓰고 있는지 확인하세요.")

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
