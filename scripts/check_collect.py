"""대시보드 "데이터 수집" 화면 흐름 확인 (webapp-testing 방식, Playwright).

    uv run python scripts/run.py --mock --no-browser     # 다른 터미널에서 (가짜 라이브 뷰 포함)
    uv run python scripts/check_collect.py

?fast=1로 열어 구간을 2초로 줄인다. 참가자 P99로 구도 2개 × 구간 6개 = 12구간을 끝까지 진행하고,
중간에 "다시 찍기"가 방금 구간을 버리고 같은 자세로 돌아가는지 확인한다.
가짜 라이브 뷰는 data/mock_dataset/에 쓰므로 실제 데이터와 섞이지 않는다.
"""

import argparse
import shutil
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PARTICIPANT = "P99"


def main() -> None:
    parser = argparse.ArgumentParser(description="데이터 수집 화면 확인")
    parser.add_argument("--url", default="http://localhost:5173")
    parser.add_argument("--screenshot", type=Path)
    parser.add_argument("--bundled", action="store_true")
    args = parser.parse_args()

    shutil.rmtree(ROOT / "data" / "mock_dataset" / PARTICIPANT, ignore_errors=True)
    errors: list[str] = []
    problems: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, channel=None if args.bundled else "chrome")
        page = browser.new_page(viewport={"width": 1200, "height": 900})
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(args.url)
        page.wait_for_selector(".card", timeout=10_000)
        page.get_by_role("link", name="데이터 수집").click()
        page.goto(f"{args.url}/#/collect?fast=1")

        page.get_by_label("참가자 번호").fill(PARTICIPANT)
        page.get_by_label("영상은 저장하지 않고 점 좌표만 저장하는 것에 동의합니다").check()
        page.get_by_role("button", name="수집 시작").click()

        segments = 0
        retried = False
        for _ in range(40):
            if page.get_by_text("수집을 마쳤습니다").is_visible():
                break
            if page.get_by_role("button", name="이 구도로 시작").is_visible():
                page.get_by_role("button", name="이 구도로 시작").click()
                continue
            start = page.get_by_role("button", name="시작", exact=True)
            start.wait_for(timeout=10_000)
            start.click()
            page.get_by_text("기록 중").wait_for(timeout=5_000)
            if not retried and segments == 1:
                page.get_by_role("button", name="다시 찍기").click()
                page.get_by_role("button", name="시작", exact=True).wait_for(timeout=5_000)
                if "바른 자세" not in page.inner_text(".collect-guide h3"):
                    problems.append("다시 찍기 뒤 같은 자세로 돌아가지 않음")
                retried = True
                continue
            page.get_by_text("저장했습니다").wait_for(timeout=10_000)
            segments += 1
            if args.screenshot and segments == 3:
                args.screenshot.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(args.screenshot), full_page=True)
        else:
            problems.append("끝까지 가지 못함")

        rows = page.locator(".collect-summary tbody tr").count()
        if rows != 12:
            problems.append(f"요약 표 {rows}줄 (12줄이어야 함)")
        browser.close()

    files = list((ROOT / "data" / "mock_dataset" / PARTICIPANT).rglob("*.jsonl.gz"))
    if len(files) != 12:
        problems.append(f"저장된 파일 {len(files)}개 (12개여야 함)")
    if problems:
        print(f"[check-collect] 문제: {problems}")
    if errors:
        print(f"[check-collect] 브라우저 콘솔 오류 {len(errors)}건: {errors[:5]}")
    if problems or errors:
        sys.exit(1)
    print(f"[check-collect] 통과 (구간 {segments}개, 파일 {len(files)}개)")


if __name__ == "__main__":
    main()
