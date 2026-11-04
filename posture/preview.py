"""개발용 미리보기 창. 점과 값을 그려 화면에 보여 주기만 하고, 프레임은 어디에도 저장하지 않는다."""

import cv2

from posture.features import AbsoluteFeatures, Landmarks

WINDOW = "WorkSense posture (preview only, not saved)"


def describe(f: AbsoluteFeatures | None) -> str:
    # OpenCV 기본 글꼴은 한글을 못 그려서 영어로 쓴다
    if f is None:
        return "no face"
    shoulders = f"neck {f.neck:.2f}" if f.neck is not None else "no shoulders"
    return f"face {f.face_scale:.3f} top {f.head_top:.3f} pitch {f.head_pitch_deg:+.1f} {shoulders}"


def show(frame, lm: Landmarks | None, text: str) -> bool:
    """점과 글자를 그린 창을 띄운다. 사용자가 q를 누르면 False."""
    if lm is not None:
        for p in (lm.nose, lm.shoulder_a, lm.shoulder_b, lm.face_left, lm.face_right, lm.forehead):
            if p is not None:
                cv2.circle(frame, (int(p.x), int(p.y)), 5, (0, 255, 0), -1)
        if lm.shoulder_a is not None and lm.shoulder_b is not None:
            a, b = lm.shoulder_a, lm.shoulder_b
            cv2.line(frame, (int(a.x), int(a.y)), (int(b.x), int(b.y)), (0, 255, 0), 2)
    cv2.putText(frame, text, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
    cv2.imshow(WINDOW, frame)
    return cv2.waitKey(1) & 0xFF != ord("q")


def close() -> None:
    cv2.destroyAllWindows()
