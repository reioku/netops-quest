"""受限终端与游戏内工具：真实工具行为 + 越权命令必须被拒。"""
from game import state
from game.lab.backend import PythonBackend
from game.lab.certs import ensure_certs
from game.shell import Shell


def _shell(level_id, session):
    ensure_certs()
    level = state.load_level(level_id)
    ws = state.create_workspace(level, session)
    backend = PythonBackend()
    backend.start(level, ws)
    return Shell(backend, ws, level), backend, ws


def test_dnsquery_and_tlsprobe_are_real():
    shell, backend, _ws = _shell("03-sni-routing", "shell-tools")
    try:
        out = shell.run("dnsquery alpha.lab --port 5354")
        assert "127.0.0.1" in out["output"]
        assert "ttl=" in out["output"]

        out = shell.run("tlsprobe 127.0.0.1:8443 --sni alpha.lab --ca certs/lab-ca.pem")
        assert "CN=alpha.lab" in out["output"]
        assert "校验通过" in out["output"]

        out = shell.run("tlsprobe 127.0.0.1:8443 --sni beta.lab --ca certs/lab-ca.pem")
        assert "校验失败" in out["output"] or "Hostname" in out["output"]
    finally:
        backend.stop()


def test_python_is_restricted_to_workspace_scripts():
    shell, backend, _ws = _shell("24-pcap-parser", "shell-python")
    try:
        assert shell.run("python -c 'print(1)'")["rc"] != 0
        assert shell.run("python ../outside.py")["rc"] != 0
        out = shell.run("python make_capture.py")
        assert out["rc"] == 0 and "capture.pcap" in out["output"]
        out = shell.run("python analyze.py capture.pcap")
        assert out["rc"] == 0
    finally:
        backend.stop()


def test_unknown_command_is_rejected():
    shell, backend, _ws = _shell("01-host-vhost", "shell-unknown")
    try:
        out = shell.run("rm -rf /")
        assert out["rc"] != 0
        assert "白名单" in out["output"]
    finally:
        backend.stop()
# 注：部分内容可能由AI生成
