"""一键自检：证书 → 关卡校验 → 测试 → 三十三关冒烟。

用法：python scripts/verify_all.py
退出码 0 表示全部通过。
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STEPS = [
    ("生成/校验实验证书", [sys.executable, str(ROOT / "scripts" / "gen_certs.py")]),
    ("关卡格式校验", [sys.executable, str(ROOT / "levels" / "validate.py")]),
    ("单元与双向测试", [sys.executable, "-m", "pytest", "-q"]),
    ("三十三关冒烟（修复前失败→修复后通过）",
     [sys.executable, str(ROOT / "scripts" / "dev_smoke_all.py")]),
]


def main() -> int:
    results = []
    for name, cmd in STEPS:
        started = time.time()
        proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        elapsed = time.time() - started
        ok = proc.returncode == 0
        results.append((name, ok, elapsed))
        print(f"[{'PASS' if ok else 'FAIL'}] {name}  ({elapsed:.1f}s)")
        if not ok:
            tail = "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-15:])
            print(tail)
    print()
    failed = [n for n, ok, _ in results if not ok]
    if failed:
        print("失败步骤：", "、".join(failed))
        return 1
    print(f"全部 {len(results)} 项检查通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
