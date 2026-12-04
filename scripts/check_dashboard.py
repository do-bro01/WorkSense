"""대시보드를 브라우저로 열어 확인한다 (webapp-testing 스킬 방식, Playwright).

    uv run python scripts/check_dashboard.py --screenshot data/dashboard.png

설치된 Chrome을 쓰므로 Playwright 브라우저를 따로 내려받지 않아도 된다. Chrome이 없으면
`uv run playwright install chromium` 후 --bundled로 실행한다.
주요 칸이 보이는지와 브라우저 콘솔 오류가 없는지 확인하고, 문제가 있으면 종료 코드 1로 끝난다.
--control을 주면 회의 모드 버튼을 눌러 일시정지 표시를 확인하고 다시 시작으로 되돌린다.
휴식 버튼도 눌러 휴식 표시를 확인하고 휴식 끝으로 되돌린다 (이슈 #24).
--respond를 주면 권고가 나올 때까지 기다렸다가 "왜?"를 펼치고 "10분 뒤에"로 권고를 내린다.
--settings를 주면 설정 화면에서 경고 시간을 1분으로 바꿔 저장되는지 보고 기본값 10초로 되돌린다.
"""

import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

EXPECTED = ["WorkSense", "환경", "자세", "작업 시간", "추세", "세션 요약"]


def main() -> None:
    parser = argparse.ArgumentParser(description="대시보드 확인")
    parser.add_argument("--url", default="http://localhost:5173")
    parser.add_argument("--screenshot", type=Path, help="화면을 저장할 경로")
    parser.add_argument("--width", type=int, default=1200)
    parser.add_argument("--bundled", action="store_true", help="설치된 Chrome 대신 Playwright 크로미움 사용")
    parser.add_argument("--expect", action="append", default=[], help="화면에 있어야 하는 글자 (여러 번 가능)")
    parser.add_argument("--control", action="store_true", help="회의 모드 켜기·다시 시작 버튼도 확인")
    parser.add_argument("--respond", action="store_true", help="권고의 왜?·10분 뒤에 버튼도 확인 (권고가 나와야 함)")
    parser.add_argument("--settings", action="store_true", help="설정 화면 저장 확인")
    args = parser.parse_args()

    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, channel=None if args.bundled else "chrome")
        page = browser.new_page(viewport={"width": args.width, "height": 900})
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(args.url)
        page.wait_for_load_state("networkidle")
        page.wait_for_selector(".card", timeout=10_000)
        page.wait_for_timeout(2500)  # 2초 주기 조회가 한 번 더 반영되도록

        text = page.inner_text("body")
        missing = [t for t in EXPECTED + args.expect if t not in text]
        if args.screenshot:
            args.screenshot.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(args.screenshot), full_page=True)
        badge = page.inner_text(".badges")

        if args.control:
            page.get_by_role("button", name="회의 모드").click()
            try:
                page.get_by_role("button", name="다시 시작").wait_for(timeout=5_000)
                paused_badge = page.inner_text(".badges")
                if "회의 중" not in paused_badge:
                    missing.append("회의 중 배지")
                if "일시정지 중이라 권고와 알림을 보류합니다" not in page.inner_text("body"):
                    missing.append("권고 보류 문구")
                print(f"[check] 회의 모드 켠 뒤: {paused_badge.replace(chr(10), ' / ')}")
                if args.screenshot:
                    page.screenshot(path=str(args.screenshot.with_stem(args.screenshot.stem + "_meeting")), full_page=True)
                page.get_by_role("button", name="다시 시작").click()
                page.get_by_role("button", name="회의 모드").wait_for(timeout=5_000)
            except Exception as exc:  # Playwright 시간 초과 등
                missing.append(f"회의 모드 버튼 동작 ({exc.__class__.__name__})")
            try:
                page.get_by_role("button", name="휴식", exact=True).click()
                page.get_by_role("button", name="휴식 끝").wait_for(timeout=5_000)
                if "휴식 중" not in page.inner_text(".badges"):
                    missing.append("휴식 중 배지")
                if "편하게 쉬세요" not in page.inner_text("body"):
                    missing.append("휴식 안내 문구")
                page.get_by_role("button", name="휴식 끝").click()
                page.get_by_role("button", name="휴식", exact=True).wait_for(timeout=5_000)
            except Exception as exc:
                missing.append(f"휴식 버튼 동작 ({exc.__class__.__name__})")
        if args.respond:
            try:
                page.get_by_role("button", name="왜?").wait_for(timeout=120_000)
                page.get_by_role("button", name="왜?").click()
                why = page.inner_text(".why")
                if not any(t in why for t in ("따로 알렸다면", "하나씩 보면", "신호 하나")):
                    missing.append("왜? 설명")
                print(f"[check] 왜?: {why.replace(chr(10), ' / ')}")
                if args.screenshot:
                    page.screenshot(path=str(args.screenshot.with_stem(args.screenshot.stem + "_why")), full_page=True)
                page.get_by_role("button", name="10분 뒤에").click()
                page.get_by_role("button", name="왜?").wait_for(state="detached", timeout=5_000)
            except Exception as exc:
                missing.append(f"권고 반응 버튼 ({exc.__class__.__name__})")
        if args.settings:
            try:
                page.get_by_role("link", name="설정").click()
                warn = page.get_by_role("radiogroup", name="나쁜 자세 경고까지")  # 카메라 간격에도 10초·30초가 있어 범위를 좁힌다
                warn.get_by_role("radio", name="1분").click()
                page.get_by_text("저장했습니다").wait_for(timeout=5_000)
                saved = page.evaluate("() => fetch('/api/settings').then(r => r.json())")
                if saved["posture_warning_after_sec"] != 60:
                    missing.append(f"설정 저장 ({saved})")
                if args.screenshot:
                    page.screenshot(path=str(args.screenshot.with_stem(args.screenshot.stem + "_settings")), full_page=True)
                warn.get_by_role("radio", name="10초").click()
                page.wait_for_timeout(500)
            except Exception as exc:
                missing.append(f"설정 화면 ({exc.__class__.__name__})")
        browser.close()

    print(f"[check] 상태 배지: {badge.replace(chr(10), ' / ')}")
    if missing:
        print(f"[check] 화면에 없는 글자: {missing}")
    if errors:
        print(f"[check] 브라우저 콘솔 오류 {len(errors)}건: {errors[:5]}")
    if missing or errors:
        sys.exit(1)
    print("[check] 통과")


if __name__ == "__main__":
    main()
