"""开发期冒烟测试：真实起实验环境 → 判定应失败 → 修好 → 判定应通过。"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from game import state
from game.judge.verdict import judge_level
from game.lab.backend import PythonBackend
from game.lab.certs import ensure_certs


def main() -> int:
    ensure_certs()
    level = state.load_level("01-host-vhost")
    ws = state.create_workspace(level, "smoke")
    backend = PythonBackend()
    backend.start(level, ws)
    try:
        before = judge_level(level, ws, "python")
        print("修复前 passed =", before["passed"])
        for p in before["probes"]:
            print("  ", p["name"], p["ok"], "|", p["reason"])

        cfg = state.read_config(ws)
        cfg["edge"]["http"]["default_vhost"] = None
        import yaml
        state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))
        backend.reload(ws)

        after = judge_level(level, ws, "python")
        print("修复后 passed =", after["passed"], "stars =", after["stars"])
        for p in after["probes"]:
            print("  ", p["name"], p["ok"], "|", p["reason"])
        return 0 if (not before["passed"]) and after["passed"] else 1
    finally:
        backend.stop()


if __name__ == "__main__":
    raise SystemExit(main())
# 注：部分内容可能由AI生成
