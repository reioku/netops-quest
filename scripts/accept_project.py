"""验收毕业项目：python scripts/accept_project.py <项目规格目录> --workspace <你的项目目录>"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from game.acceptance import format_report, run_acceptance  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="用真实探针验收毕业项目")
    parser.add_argument("spec_dir", help="含 acceptance.yaml 的项目目录")
    parser.add_argument("--workspace", default=".", help="你的项目目录")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--timeout", type=float, default=5.0)
    args = parser.parse_args()

    spec_path = Path(args.spec_dir) / "acceptance.yaml"
    if not spec_path.exists():
        print(f"找不到验收规格: {spec_path}")
        return 2
    report = run_acceptance(spec_path, Path(args.workspace), timeout=args.timeout)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    else:
        print(format_report(report))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
# 注：部分内容可能由AI生成
