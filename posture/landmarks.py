"""프레임 → MediaPipe Pose·Face → 특징값 계산에 쓰는 점만 추린 Landmarks.

랜드마크 원본 전체는 여기서 버리고, 필요한 점만 픽셀 좌표로 바꿔 넘긴다.
"""

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions
from mediapipe.tasks.python import vision

from posture.download_models import model_path
from posture.features import Landmarks, Point

# Pose Landmarker 번호
NOSE, LEFT_SHOULDER, RIGHT_SHOULDER = 0, 11, 12
# Face Landmarker 번호: 얼굴 좌우 끝, 이마 끝(정수리 대신)
FACE_EDGE_A, FACE_EDGE_B, FOREHEAD = 234, 454, 10


def _model(name: str) -> BaseOptions:
    # 경로 대신 파일 내용을 넘긴다. MediaPipe는 윈도우에서 한글이 든 경로(예: 바탕 화면)를 열지 못한다.
    return BaseOptions(model_asset_buffer=model_path(name).read_bytes())


class Detector:
    def __init__(self):
        self.pose = vision.PoseLandmarker.create_from_options(
            vision.PoseLandmarkerOptions(
                base_options=_model("pose_landmarker_full.task"),
                num_poses=1,
            )
        )
        self.face = vision.FaceLandmarker.create_from_options(
            vision.FaceLandmarkerOptions(
                base_options=_model("face_landmarker.task"),
                num_faces=1,
                output_facial_transformation_matrixes=True,
            )
        )

    def detect(self, frame_bgr: np.ndarray) -> Landmarks | None:
        """사람(어깨·코)을 못 찾으면 None. 얼굴만 못 찾으면 얼굴 점이 None인 Landmarks."""
        h, w = frame_bgr.shape[:2]
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB))

        pose = self.pose.detect(image)
        if not pose.pose_landmarks:
            return None
        body = pose.pose_landmarks[0]

        def px(lm, visibility: float = 1.0) -> Point:
            return Point(lm.x * w, lm.y * h, visibility)

        def body_point(i: int) -> Point:
            lm = body[i]
            return px(lm, lm.visibility if lm.visibility is not None else 0.0)

        face = self.face.detect(image)
        face_left = face_right = forehead = rotation = None
        if face.face_landmarks:
            pts = face.face_landmarks[0]
            face_left, face_right, forehead = px(pts[FACE_EDGE_A]), px(pts[FACE_EDGE_B]), px(pts[FOREHEAD])
            if face.facial_transformation_matrixes:
                rotation = np.asarray(face.facial_transformation_matrixes[0])[:3, :3].tolist()

        return Landmarks(
            nose=body_point(NOSE),
            shoulder_a=body_point(LEFT_SHOULDER),
            shoulder_b=body_point(RIGHT_SHOULDER),
            face_left=face_left,
            face_right=face_right,
            forehead=forehead,
            rotation=rotation,
            image_height=h,
        )

    def close(self) -> None:
        self.pose.close()
        self.face.close()
