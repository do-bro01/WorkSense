"""MediaPipe 모델 파일(.task)을 data/models/에 받는다. 이미 있으면 건너뛴다.

    uv run python -m posture.download_models
"""

from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "data" / "models"

MODELS = {
    "pose_landmarker_full.task": "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/latest/pose_landmarker_full.task",
    "face_landmarker.task": "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task",
}


def model_path(name: str) -> Path:
    path = MODEL_DIR / name
    if not path.exists():
        raise FileNotFoundError(f"{path}가 없습니다. 먼저 `uv run python -m posture.download_models`를 실행하세요.")
    return path


def ensure_models() -> None:
    """없는 모델만 받는다. calibration과 자세 분석 프로세스가 시작할 때 부른다."""
    if any(not (MODEL_DIR / name).exists() for name in MODELS):
        main()


def main() -> None:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for name, url in MODELS.items():
        path = MODEL_DIR / name
        if path.exists():
            print(f"[models] 있음: {path.name}")
            continue
        print(f"[models] 받는 중: {name}")
        tmp = path.with_suffix(".part")
        with httpx.stream("GET", url, follow_redirects=True, timeout=60.0) as res:
            res.raise_for_status()
            with tmp.open("wb") as f:
                for chunk in res.iter_bytes():
                    f.write(chunk)
        tmp.replace(path)  # 중간에 끊겨도 깨진 파일이 정상 파일처럼 남지 않게
        print(f"[models] 완료: {path.name} ({path.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
