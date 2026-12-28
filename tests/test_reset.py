"""reset 幂等：任何次数重置后，workspace 内容与判定结果一致。"""
import hashlib

from game import state
from game.judge.verdict import judge_level
from game.lab.backend import PythonBackend
from game.lab.certs import ensure_certs


def _digest(ws):
    h = hashlib.sha256()
    for p in sorted(ws.rglob("*")):
        if p.is_file():
            h.update(str(p.relative_to(ws)).encode())
            h.update(p.read_bytes())
    return h.hexdigest()


def test_reset_is_idempotent():
    ensure_certs()
    level = state.load_level("01-host-vhost")
    backend = PythonBackend()
    ws1 = state.create_workspace(level, "reset-test")
    d1 = _digest(ws1)
    backend.start(level, ws1)
    try:
        first = judge_level(level, ws1, "python")["passed"]
        backend.stop()
        ws2 = state.reset_workspace(level, "reset-test")
        assert _digest(ws2) == d1
        backend.start(level, ws2)
        second = judge_level(level, ws2, "python")["passed"]
        assert first == second is False
    finally:
        backend.stop()
# 注：部分内容可能由AI生成
