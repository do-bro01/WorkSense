"""평가 보고서: 묶은 알림과 따로 알림의 알림 수, 회복 비율, 잘못된 알림 비율 (PROJECT_GUIDE.md 11장).

    uv run python scripts/evaluation_report.py              # data/worksense.db
    uv run python scripts/evaluation_report.py --db 경로

마크다운 표를 출력한다. 서버를 끄지 않아도 읽을 수 있다.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.app.config import db_path_from_env  # noqa: E402
from backend.app.database.db import Database  # noqa: E402
from backend.app.evaluation import mode_stats, render_markdown  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="평가 보고서")
    parser.add_argument("--db", type=Path, default=db_path_from_env(), help="SQLite 파일")
    args = parser.parse_args()
    if not args.db.exists():
        sys.exit(f"[report] DB가 없습니다: {args.db}")
    print(render_markdown(mode_stats(Database(args.db))))


if __name__ == "__main__":
    main()
