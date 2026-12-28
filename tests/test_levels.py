"""关卡静态校验：schema + 语义规则 + 唯一 id。"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_levels_validate():
    proc = subprocess.run([sys.executable, str(ROOT / "levels" / "validate.py")],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_level_ids_unique_and_ordered():
    from game import state

    levels = state.list_levels()
    ids = [lv["id"] for lv in levels]
    assert len(ids) == len(set(ids))
    assert ids == sorted(ids)
    assert len(ids) >= 5


def test_every_level_has_three_hints_and_probes():
    from game import state

    for lv in state.list_levels():
        assert len(lv["hints"]) == 3, lv["id"]
        assert lv["success"]["probes"], lv["id"]
        assert lv["debrief"]["incident"], lv["id"]
# 注：部分内容可能由AI生成
