"""대시보드 "데이터 수집" 화면 흐름 확인 (webapp-testing 방식, Playwright).

    uv run python scripts/run.py --mock --no-browser     # 다른 터미널에서 (가짜 라이브 뷰 포함)
    uv run python scripts/check_collect.py

?fast=1로 열어 구간을 2초로 줄인다. 참가자 P99로 어깨 구도 6구간(기준 자세 + 자세 5가지)을 끝까지 진행하고 확인한다.
- 기록 중 "다시 찍기"가 방금 구간을 버리고 같은 자세로 돌아가는지
- 끝난 뒤 목록에서 찍은 구간을 눌러 다시 찍으면 그 자세 파일이 새 파일로 바뀌는지 (파일 수는 그대로)
- 다시 들어가면 저장된 파일 기준으로 진행 상황이 보이는지 (GET /record/progress)
- 확인용(머리만) 모드가 head_only 폴더에 쓰는지 (P98, 1구간)
가짜 라이브 뷰는 data/mock_dataset/에 쓰므로 실제 데이터와 섞이지 않는다.
"""

import argparse
import shutil
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PARTICIPANT = "P99"
CHECK_PARTICIPANT = "P98"


def main() -> None:
    parser = argparse.ArgumentParser(description="데이터 수집 화면 확인")
    parser.add_argument("--url", default="http://localhost:5173")
    parser.add_argument("--screenshot", type=Path)
    parser.add_argument("--bundled", action="store_true")
    args = parser.parse_args()

    mock_root = ROOT / "data" / "mock_dataset"
    for pid in (PARTICIPANT, CHECK_PARTICIPANT):
        shutil.rmtree(mock_root / pid, ignore_errors=True)
    errors: list[str] = []
    problems: list[str] = []

    def enter(page, pid: str, check: bool = False) -> None:
        page.goto(f"{args.url}/#/")
        page.wait_for_selector(".card", timeout=10_000)
        page.goto(f"{args.url}/#/collect?fast=1")
        page.get_by_label("참가자 번호").fill(pid)
        page.get_by_label("영상은 저장하지 않고 점 좌표만 저장하는 것에 동의합니다").check()
        if check:
            page.get_by_text("진행자용: 확인용 촬영").click()
            page.get_by_role("button", name="확인용으로 시작").click()
        else:
            page.get_by_role("button", name="수집 시작").click()

    def record_one(page) -> None:
        start = page.get_by_role("button", name="시작", exact=True)
        start.wait_for(timeout=10_000)
        start.click()
        page.get_by_text("기록 중").wait_for(timeout=5_000)
        page.get_by_text("저장했습니다").wait_for(timeout=10_000)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, channel=None if args.bundled else "chrome")
        page = browser.new_page(viewport={"width": 1200, "height": 900})
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(args.url)
        page.wait_for_selector(".card", timeout=10_000)
        page.get_by_role("link", name="데이터 수집").click()
        enter(page, PARTICIPANT)

        if "홀수 번호" not in page.inner_text(".collect-guide"):
            problems.append("높이 안내(홀수 번호)가 보이지 않음")
        if "확인용" in page.inner_text(".collect .card-head"):
            problems.append("학습용으로 시작했는데 확인용으로 표시됨")

        segments = 0
        retried = False
        for _ in range(20):
            if page.get_by_text("수집을 마쳤습니다").is_visible():
                break
            if page.get_by_role("button", name="이 구도로 시작").is_visible():
                page.get_by_role("button", name="이 구도로 시작").click()
                continue
            if not retried and segments == 1:
                start = page.get_by_role("button", name="시작", exact=True)
                start.wait_for(timeout=10_000)
                start.click()
                page.get_by_text("기록 중").wait_for(timeout=5_000)
                page.get_by_role("button", name="다시 찍기").click()
                page.get_by_role("button", name="시작", exact=True).wait_for(timeout=5_000)
                if "바른 자세" not in page.inner_text(".collect-guide h3"):
                    problems.append("기록 중 다시 찍기 뒤 같은 자세로 돌아가지 않음")
                retried = True
                continue
            record_one(page)
            segments += 1
            if args.screenshot and segments == 3:
                args.screenshot.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(args.screenshot), full_page=True)
        else:
            problems.append("끝까지 가지 못함")

        rows = page.locator(".collect-summary tbody tr").count()
        if rows != 6:
            problems.append(f"요약 표 {rows}줄 (6줄이어야 함)")

        # 끝난 뒤 목록에서 "바른 자세"를 눌러 다시 찍기
        folder = mock_root / PARTICIPANT / "shoulders"
        before = sorted(folder.glob("good-*.jsonl.gz"))
        page.wait_for_timeout(1100)  # 파일 이름이 초 단위라 같은 이름이 되지 않게
        page.locator(".step-pick", has_text="바른 자세").click()
        if "다시 찍기" not in page.inner_text(".collect-guide .panel-kicker"):
            problems.append("목록에서 고른 구간이 다시 찍기로 표시되지 않음")
        record_one(page)
        page.get_by_text("수집을 마쳤습니다").wait_for(timeout=5_000)
        after = sorted(folder.glob("good-*.jsonl.gz"))
        if len(after) != 1 or after == before:
            problems.append(f"다시 찍은 뒤 바른 자세 파일 {before} → {after} (새 파일 하나여야 함)")

        # 목록에서 골랐다가 취소하면 원래 화면으로
        page.locator(".step-pick", has_text="목 빼기").click()
        page.get_by_role("button", name="취소").click()
        page.get_by_text("수집을 마쳤습니다").wait_for(timeout=5_000)

        # 다시 들어가면 저장된 파일 기준으로 다 끝난 상태
        page.reload()
        enter(page, PARTICIPANT)
        try:
            page.get_by_text("수집을 마쳤습니다").wait_for(timeout=5_000)
        except Exception:
            problems.append("다시 들어갔을 때 저장된 진행 상황이 보이지 않음")

        # 확인용 모드
        enter(page, CHECK_PARTICIPANT, check=True)
        if "확인용" not in page.inner_text(".collect .card-head"):
            problems.append("확인용 모드 표시가 없음")
        page.get_by_role("button", name="이 구도로 시작").click()
        record_one(page)
        if not list((mock_root / CHECK_PARTICIPANT / "head_only").glob("baseline-*.jsonl.gz")):
            problems.append("확인용 모드가 head_only 폴더에 쓰지 않음")
        browser.close()

    files = list((mock_root / PARTICIPANT).rglob("*.jsonl.gz"))
    if len(files) != 6:
        problems.append(f"저장된 파일 {len(files)}개 (6개여야 함)")
    for pid in (PARTICIPANT, CHECK_PARTICIPANT):
        shutil.rmtree(mock_root / pid, ignore_errors=True)
    if problems:
        print(f"[check-collect] 문제: {problems}")
    if errors:
        print(f"[check-collect] 브라우저 콘솔 오류 {len(errors)}건: {errors[:5]}")
    if problems or errors:
        sys.exit(1)
    print(f"[check-collect] 통과 (구간 {segments}개 + 다시 찍기 1개, 파일 {len(files)}개, 확인용 1구간)")


if __name__ == "__main__":
    main()
