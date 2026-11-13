"""분석 루프 안에서 쓰는 작은 상태 기계들. 시간은 time.monotonic() 초로 받아 테스트할 수 있게 둔다.

- CalibrationJob: 웹에서 요청한 바른 자세 기준값 등록 (카운트다운 → 기록 → 중앙값)
- SendThrottle: 라이브 뷰 때문에 자주 분석해도 서버 전송 간격은 원래 모드대로 지킨다
"""

from posture.features import AbsoluteFeatures, baseline_from

MIN_USABLE_SHARE = 0.5  # 얼굴을 찾은 프레임이 이 비율보다 적으면 등록하지 않는다 (calibrate.py와 같음)


class CalibrationJob:
    def __init__(self, started: float, countdown: float = 5.0, seconds: float = 30.0):
        self.started = started
        self.countdown = countdown
        self.seconds = seconds
        self._samples: list[AbsoluteFeatures] = []
        self._total = 0
        self._result: AbsoluteFeatures | None = None
        self.finished = False

    def feed(self, now: float, features: AbsoluteFeatures | None) -> dict:
        """분석 한 번의 결과를 넣고 진행 상황을 돌려준다. 화면은 이 값으로 카운트다운·진행 막대를 그린다."""
        elapsed = now - self.started
        if not self.finished and elapsed < self.countdown:
            return self._progress("countdown", self.countdown - elapsed)
        if not self.finished and elapsed < self.countdown + self.seconds:
            self._total += 1
            if features is not None:
                self._samples.append(features)
            return self._progress("recording", self.countdown + self.seconds - elapsed)
        if not self.finished:
            self.finished = True
            if self._samples and len(self._samples) >= self._total * MIN_USABLE_SHARE:
                self._result = baseline_from(self._samples)
        return self._progress("done" if self._result is not None else "failed", 0.0)

    def _progress(self, phase: str, left: float) -> dict:
        return {"phase": phase, "left": round(max(left, 0.0), 1), "frames": len(self._samples), "total": self._total}

    def result(self) -> AbsoluteFeatures | None:
        return self._result


class SendThrottle:
    def __init__(self, period: float):
        self.period = period
        self._last: float | None = None

    def ready(self, now: float) -> bool:
        if self._last is not None and now - self._last < self.period - 1e-9:
            return False
        self._last = now
        return True
