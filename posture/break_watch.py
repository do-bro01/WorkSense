"""휴식 중 사람 확인 (이슈 #24, 설계 2026-11-13 4.6). 카메라·서버 없이 테스트할 수 있게 순수하게 둔다.

휴식 버튼을 누른 뒤 자리를 떠났다가(사람 없음) 돌아와 연속 RETURN_COUNT번 보이면 휴식을 끝낸다.
자리를 떠나지 않고 쉬는 경우(계속 보임)는 자동으로 끝내지 않는다. "다시 시작" 버튼이나 자동 해제로 끝난다.
"""

RETURN_COUNT = 2  # 10초 간격 확인이라 약 20초


class BreakWatch:
    def __init__(self):
        self._left = False
        self._seen = 0

    def see(self, person: bool) -> bool:
        """확인 한 번의 결과를 넣는다. 휴식을 끝낼 때가 되면 True."""
        if not person:
            self._left = True
            self._seen = 0
            return False
        if not self._left:
            return False
        self._seen += 1
        return self._seen >= RETURN_COUNT
