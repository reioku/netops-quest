"""审查报告整改回归：证书失败分支、Docker reload、端口冲突预检、路径越界、校验回退。"""
import socket
import sys
from pathlib import Path

import pytest

from game import state
from game.judge.prober import _finish
from game.lab.backend import DockerBackend, PythonBackend
from game.shell import Shell


def test_finish_cert_cn_mismatch_has_readable_reason():
    spec = {"name": "cert-cn"}
    checks = [{"check": "cert_cn", "pass": False, "expected": "want.lab", "actual": "other.lab"}]
    evidence = {"cert": {"subject_cn": "other.lab", "san": ["other.lab"]}}
    result = _finish(spec, checks, evidence, "127.0.0.1", 8443, "want.lab")
    assert result["ok"] is False
    assert "other.lab" in result["reason"] and "want.lab" in result["reason"]


def test_docker_backend_exposes_errors_interface():
    backend = DockerBackend()
    assert backend.errors == []


def test_expected_dead_port_conflict_is_reported():
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", 18082))
    srv.listen(1)
    try:
        level = state.load_level("02-dns-blackhole")
        with pytest.raises(RuntimeError, match="端口冲突"):
            PythonBackend._check_expected_dead_ports(level)
    finally:
        srv.close()


def test_issue_cert_rejects_path_escape(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    shutil = __import__("shutil")
    shutil.copytree(state.CERT_DIR, ws / "certs")
    shell = Shell(None, ws, {})
    for out in ("../escape.pem", "/tmp/escape.pem", "certs/../escape.pem"):
        result = shell.run(f"issue-cert --cn a.lab --out {out}")
        assert result["rc"] != 0 or "已签发证书" not in result["output"]
    assert not (tmp_path / "escape.pem").exists()


def test_validate_manual_fallback_supports_all_probe_kinds():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "levels"))
    import validate

    assert validate._manual({"kind": "placeholder"})  # 缺字段会报错，不抛 NameError
    level = {
        "id": "x", "title": "x", "story": "x", "topology": {}, "faults": [],
        "hints": [1, 2, 3], "debrief": {}, "workspace": {"lab.yaml": ""},
        "success": {"probes": [{"kind": "connect", "target": "a", "port": 80},
                               {"kind": "script", "run": "x.py"}]},
    }
    assert validate._manual(level) == []
