"""프레임 → MediaPipe Pose·Face → 특징값 계산에 쓰는 점만 추린 Landmarks.

특징값에 쓰는 점은 픽셀 좌표로 바꿔 넘기고, 원본 점 좌표(정규화)도 함께 넘긴다.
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
        """얼굴도 몸도 못 찾으면 None. 하나만 찾으면 못 찾은 쪽 점이 None인 Landmarks."""
        h, w = frame_bgr.shape[:2]
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB))

        def px(lm, visibility: float = 1.0) -> Point:
            return Point(lm.x * w, lm.y * h, visibility)

        face = self.face.detect(image)
        face_left = face_right = forehead = rotation = face_mesh = None
        if face.face_landmarks:
            pts = face.face_landmarks[0]
            face_left, face_right, forehead = px(pts[FACE_EDGE_A]), px(pts[FACE_EDGE_B]), px(pts[FOREHEAD])
            face_mesh = tuple((p.x, p.y, p.z) for p in pts)
            if face.facial_transformation_matrixes:
                rotation = np.asarray(face.facial_transformation_matrixes[0])[:3, :3].tolist()

        # 어깨가 화면 아래로 잘리면 몸을 못 찾을 수 있다. 얼굴만 있어도 쓸 수 있는 프레임이다
        nose = shoulder_a = shoulder_b = pose_points = None
        pose = self.pose.detect(image)
        if pose.pose_landmarks:
            body = pose.pose_landmarks[0]
            pose_points = tuple((p.x, p.y, p.z, p.visibility if p.visibility is not None else 0.0) for p in body)

            def body_point(i: int) -> Point:
                lm = body[i]
                return px(lm, lm.visibility if lm.visibility is not None else 0.0)

            nose, shoulder_a, shoulder_b = body_point(NOSE), body_point(LEFT_SHOULDER), body_point(RIGHT_SHOULDER)

        if face_left is None and nose is None:
            return None
        return Landmarks(
            face_left=face_left,
            face_right=face_right,
            forehead=forehead,
            rotation=rotation,
            nose=nose,
            shoulder_a=shoulder_a,
            shoulder_b=shoulder_b,
            image_width=w,
            image_height=h,
            face_mesh=face_mesh,
            pose_points=pose_points,
        )

    def close(self) -> None:
        self.pose.close()
        self.face.close()
