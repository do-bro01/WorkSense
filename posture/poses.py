"""M1 실험에서 취하는 자세 (docs/specs/자세분석_프로세스.md 6장 M1). 표에 나오는 순서이기도 하다."""

POSES = {
    "good": "바른 자세",
    "closer": "바른 자세로 화면에 다가가기",
    "neck_forward": "목만 앞으로 빼기",
    "head_down": "고개 숙이기",
    "slouch": "상체 전체 숙이기",
}

# 자세 모델이 구별하는 자세 4가지. 나쁜 자세는 목 빼기(목·상체가 화면 쪽으로 나온 것 전체)다.
# 2026-11-16: 정면 카메라로는 상체 숙이기(slouch)와 목 빼기가 구별되지 않아(촬영하며 확인) 목 빼기로 합쳤다.
# 아래 보기(필기·읽기)는 작업의 일부라 바로 나쁜 자세로 보지 않는다.
CLASSES = ("good", "closer", "neck_forward", "looking_down")
BAD_CLASSES = ("neck_forward",)
