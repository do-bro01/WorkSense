"""M1 실험: 한 자세를 30초 동안 취하고 특징값만 JSONL로 기록한다 (docs/specs/자세분석_프로세스.md 6장 M1).

    uv run python -m posture.experiment --pose good --preview
    uv run python -m posture.experiment --pose head_down

자세: good(바른 자세), closer(다가가기), neck_forward(목 빼기), head_down(고개 숙이기), slouch(상체 숙이기).
결과는 data/experiments/에 쌓이고, `python -m posture.summarize data/experiments`로 표를 만든다.

영상·이미지는 저장하지 않는다. --preview 창은 화면에 보여 주기만 한다.
"""

import argparse
import json
import time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import cv2

from posture.camera import Camera, CameraUnavailable
from posture.features import Landmarks, compute_features
from posture.landmarks import Detector
from posture.poses import POSES

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data" / "experiments"
WINDOW = "WorkSense posture (preview only, not saved)"


def draw(frame, lm: Landmarks | None, text: str) -> None:
    """미리보기 창에 점과 글자를 그린다. 창에만 보이고 저장하지 않는다."""
    if lm is not None:
        for p in (lm.nose, lm.shoulder_a, lm.shoulder_b, lm.face_left, lm.face_right, lm.forehead):
            if p is not None:
                cv2.circle(frame, (int(p.x), int(p.y)), 5, (0, 255, 0), -1)
        cv2.line(frame, (int(lm.shoulder_a.x), int(lm.shoulder_a.y)), (int(lm.shoulder_b.x), int(lm.shoulder_b.y)), (0, 255, 0), 2)
    # OpenCV 기본 글꼴은 한글을 못 그려서 영어로 쓴다
    cv2.putText(frame, text, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)
    cv2.imshow(WINDOW, frame)


def main() -> None:
    parser = argparse.ArgumentParser(description="M1 자세 실험 기록")
    parser.add_argument("--pose", required=True, choices=list(POSES), help="취할 자세")
    parser.add_argument("--person", default="dongkyu", help="기록한 사람 (파일 이름과 기록에 들어간다)")
    parser.add_argument("--seconds", type=float, default=30.0, help="기록 시간(초)")
    parser.add_argument("--rate", type=float, default=2.0, help="초당 분석 횟수")
    parser.add_argument("--countdown", type=float, default=5.0, help="자세를 잡을 준비 시간(초)")
    parser.add_argument("--camera", type=int, default=0, help="카메라 번호")
    parser.add_argument("--backend", default=None, help="카메라 백엔드 강제 (윈도우: MSMF, DSHOW)")
    parser.add_argument("--preview", action="store_true", help="점을 그린 미리보기 창 띄우기 (저장 안 함)")
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = OUT_DIR / f"{stamp}_{args.person}_{args.pose}.jsonl"

    detector = Detector()
    try:
        with Camera(args.camera, args.backend) as cam:
            print(f"[experiment] 카메라 {args.camera}번 ({cam.backend_name})")
            print(f"[experiment] '{POSES[args.pose]}' 자세를 잡으세요. {args.countdown:.0f}초 뒤 {args.seconds:.0f}초 동안 기록합니다.")
            record(cam, detector, args, out_path)
    except CameraUnavailable as exc:
        print(f"[experiment] {exc}")
    finally:
        detector.close()
        cv2.destroyAllWindows()


def record(cam: Camera, detector: Detector, args, out_path: Path) -> None:
    period = 1.0 / args.rate
    start = time.monotonic()
    rec_start = start + args.countdown
    last = 0.0
    total = usable = 0
    analysis_ms: list[float] = []

    with out_path.open("w", encoding="utf-8") as out:
        while True:
            frame = cam.read()  # 분석하지 않는 프레임도 읽어서 버려야 오래된 프레임이 쌓이지 않는다
            now = time.monotonic()
            if now - rec_start >= args.seconds:
                break
            if frame is None or now - last < period:
                if args.preview and frame is not None:
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break
                continue
            last = now

            t0 = time.perf_counter()
            lm = detector.detect(frame)
            features = compute_features(lm) if lm is not None else None
            ms = (time.perf_counter() - t0) * 1000

            recording = now >= rec_start
            if recording:
                total += 1
                analysis_ms.append(ms)
                row = {
                    "captured_at": datetime.now(timezone.utc).isoformat(),
                    "person": args.person,
                    "pose": args.pose,
                    "status": "ok" if features else "no_person",
                    # 왜 못 썼는지: 사람(어깨·코)을 못 찾음 / 찾았지만 흐릿하거나 얼굴 없음
                    "reason": None if features else ("no_pose" if lm is None else "unusable"),
                    "features": asdict(features) if features else None,
                    "analysis_ms": round(ms, 1),
                }
                usable += features is not None
                out.write(json.dumps(row, ensure_ascii=False) + "\n")

            if args.preview:
                left = (rec_start - now) if not recording else args.seconds - (now - rec_start)
                label = f"{'REC' if recording else 'READY'} {args.pose} {left:4.1f}s"
                if features:
                    pitch = f"{features.head_pitch_deg:+.1f}" if features.head_pitch_deg is not None else "-"
                    label += f" face {features.face_scale:.2f} neck {features.neck:.2f} pitch {pitch}"
                draw(frame, lm, label)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
            del frame  # 분석이 끝난 프레임은 바로 버린다

    rate = total / args.seconds if total else 0
    avg_ms = sum(analysis_ms) / len(analysis_ms) if analysis_ms else 0
    print(f"[experiment] 기록 {total}개 (사용 가능 {usable}개), 초당 {rate:.1f}회, 분석 평균 {avg_ms:.0f}ms")
    print(f"[experiment] 저장: {out_path.relative_to(ROOT)}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("[experiment] 중단")
