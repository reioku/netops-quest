"""生成实验室证书（可选 --force 重签全部）。"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from game.lab.certs import ensure_certs  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    d = ensure_certs(force=args.force)
    print(f"证书就绪: {d}")
# 注：部分内容可能由AI生成
