"""대시보드 "자세 보기" 화면 확인 (webapp-testing 방식, Playwright).

    uv run python scripts/run.py --mock --no-browser     # 다른 터미널에서 (가짜 라이브 뷰 포함)
    uv run python scripts/check_live.py --screenshot data/screens/live.png

확인하는 것
- 헤더의 이동 링크로 자세 보기에 들어가고, 대시보드로 돌아온다
- 캔버스가 그려지고, 자세 4가지 확률 막대가 보인다
- "영상 보기" 스위치는 꺼짐으로 시작하고, 누르면 켜짐이 된다 (새로고침해도 기억)
- 기준 자세 다시 잡기를 누르면 카운트다운·진행·완료 표시가 나온다
- 브라우저 콘솔 오류가 없다
"""

import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

LABELS = ["바른 자세", "화면에 다가가기 (바른 자세로)", "거북목 (나쁜 자세)", "아래 보기"]


def main() -> None:
    parser = argparse.ArgumentParser(description="자세 보기 화면 확인")
    parser.add_argument("--url", default="http://localhost:5173")
    parser.add_argument("--screenshot", type=Path)
    parser.add_argument("--width", type=int, default=1200)
    parser.add_argument("--bundled", action="store_true")
    parser.add_argument("--dark", action="store_true", help="다크 테마로 확인")
    args = parser.parse_args()

    errors: list[str] = []
    problems: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, channel=None if args.bundled else "chrome")
        page = browser.new_page(viewport={"width": args.width, "height": 900}, color_scheme="dark" if args.dark else "light")
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(args.url)
        page.wait_for_selector(".card", timeout=10_000)

        page.get_by_role("link", name="자세 보기").click()
        page.wait_for_selector("canvas.live-canvas", timeout=10_000)
        page.wait_for_timeout(1500)
        text = page.inner_text("main")
        problems += [f"글자 없음: {t}" for t in LABELS if t not in text]
        if page.locator(".prob-bar").count() != 5:
            problems.append(f"확률 막대 {page.locator('.prob-bar').count()}개")
        switch = page.get_by_role("switch", name="영상 보기")
        if switch.get_attribute("aria-checked") != "false":
            problems.append("영상 보기가 켜진 채로 시작")
        switch.click()
        page.wait_for_timeout(300)
        if switch.get_attribute("aria-checked") != "true":
            problems.append("영상 보기 스위치가 켜지지 않음")
        painted = page.evaluate(
            """() => { const c = document.querySelector('canvas.live-canvas');
                const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
                let n = 0; for (let i = 3; i < d.length; i += 4 * 97) if (d[i] > 0) n++; return n; }"""
        )
        if painted < 50:
            problems.append(f"캔버스에 그린 것이 거의 없음 ({painted})")
        if args.screenshot:
            args.screenshot.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(args.screenshot), full_page=True)

        page.reload()
        page.wait_for_selector("canvas.live-canvas", timeout=10_000)
        if page.get_by_role("switch", name="영상 보기").get_attribute("aria-checked") != "true":
            problems.append("영상 보기 선택을 기억하지 못함")
        page.get_by_role("switch", name="영상 보기").click()  # 다음 확인을 위해 끈다

        page.get_by_role("button", name="기준 자세 다시 잡기").click()
        try:
            page.get_by_text("기록 중").wait_for(timeout=8_000)
            page.get_by_text("기준 자세를 등록했습니다").wait_for(timeout=10_000)
        except Exception as exc:
            problems.append(f"기준 자세 등록 표시 ({exc.__class__.__name__})")

        page.get_by_role("link", name="대시보드").click()
        page.wait_for_selector(".now", timeout=5_000)
        browser.close()

    if problems:
        print(f"[check-live] 문제: {problems}")
    if errors:
        print(f"[check-live] 브라우저 콘솔 오류 {len(errors)}건: {errors[:5]}")
    if problems or errors:
        sys.exit(1)
    print("[check-live] 통과")


if __name__ == "__main__":
    main()
