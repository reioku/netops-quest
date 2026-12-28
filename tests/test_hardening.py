"""审查报告整改回归：证书失败分支、Docker reload、端口冲突预检、路径越界、校验回退。"""
import asyncio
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
    (ws / "certs").mkdir()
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


def test_shell_blocks_combined_write_flags_and_file_scheme(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    shell = Shell(None, ws, {})
    for args in (
        ["-s", "-oC:/outside.txt", "http://127.0.0.1/"],
        ["-s", "--output=C:/outside.txt", "http://127.0.0.1/"],
        ["-s", "-o", "../outside.txt", "http://127.0.0.1/"],
        ["-s", "--dump-header=../outside.txt", "http://127.0.0.1/"],
        ["-s", "file:///C:/Windows/win.ini"],
    ):
        assert shell._suspicious_args(args), f"应拒绝: {args}"
    assert shell._suspicious_args(["-s", "-o", "out.txt", "http://127.0.0.1/"]) is None
    assert shell._suspicious_args(["-s", "--output=out.txt", "http://127.0.0.1/"]) is None


def test_frontend_escapes_untrusted_interpolations():
    src = (Path(__file__).resolve().parents[1] / "web" / "app.js").read_text(encoding="utf-8")
    for raw in ("${p.reason}", "${p.name}", "${level.story}", "${f.desc}", "${h}"):
        assert raw not in src, f"存在未转义插值: {raw}"
    assert "escapeHtml(p.reason)" in src
    assert "escapeHtml(level.story)" in src


def test_local_host_guard_rejects_foreign_host(monkeypatch):
    from game.api import _local_host_guard

    monkeypatch.delenv("NETOPS_ALLOW_REMOTE_HOST", raising=False)

    class Req:
        def __init__(self, host):
            self.headers = {"host": host}

    class Resp:
        def __init__(self, status_code):
            self.status_code = status_code

    async def ok(_req):
        return Resp(200)

    assert asyncio.run(_local_host_guard(Req("evil.example:8080"), ok)).status_code == 403
    assert asyncio.run(_local_host_guard(Req("127.0.0.1:8080"), ok)).status_code == 200
    assert asyncio.run(_local_host_guard(Req("[::1]:8080"), ok)).status_code == 200


def test_docker_reload_restarts_coredns(monkeypatch):
    calls = []

    class Proc:
        returncode = 0
        stdout = "edge\ndns\nbackup\n"
        stderr = ""

    def fake_compose(self, *args, timeout=120.0):
        calls.append(args)
        return Proc()

    monkeypatch.setattr(DockerBackend, "_compose", fake_compose)
    backend = DockerBackend()
    msg = backend.reload(Path("."))
    assert "dns restart" in msg
    assert ("restart", "dns") in calls
    assert ("exec", "-T", "edge", "nginx", "-s", "reload") in calls
    assert ("exec", "-T", "backup", "nginx", "-s", "reload") in calls
