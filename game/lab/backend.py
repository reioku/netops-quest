"""实验后端：Docker 优先，纯 Python 回退。两者对控制面暴露同一接口。"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LABS_DIR = ROOT / "labs"


class PythonBackend:
    """纯 Python 回退：真实 socket/TLS/HTTP/DNS 服务，全部监听 127.0.0.1。"""

    name = "python"
    label = "纯 Python 回退模式（简化模式：无独立容器网络，DNS 需用 --resolve/dig 指定）"

    def __init__(self) -> None:
        self.process = None

    @property
    def errors(self) -> list[str]:
        return list(getattr(self.process, "errors", []) or [])

    @staticmethod
    def _check_expected_dead_ports(level: dict) -> None:
        """预检「期望不可达」的探测目标，避免宿主程序占端口导致关卡永远无解。"""
        import socket

        for probe in (level.get("success") or {}).get("probes") or []:
            if probe.get("kind") != "tcp" or not probe.get("expect_connect_fail"):
                continue
            host, port = probe.get("connect_ip"), probe.get("port")
            if not host or not port:
                continue
            try:
                with socket.create_connection((host, int(port)), timeout=0.3):
                    pass
            except OSError:
                continue
            raise RuntimeError(
                f"端口冲突：{host}:{port} 已被本机其它程序监听，而本关要求它不可达；"
                f"请关闭占用该端口的程序后重试（netstat -ano | findstr :{port}）"
            )

    def start(self, level: dict, workspace: Path) -> dict:
        self._check_expected_dead_ports(level)
        from game.lab.edge import LabProcess

        self.stop()
        self.process = LabProcess(workspace)
        info = self.process.start()
        return {"backend": self.name, "label": self.label,
                "errors": info["errors"]}

    def stop(self) -> None:
        if self.process:
            self.process.stop()
            self.process = None

    def reload(self, workspace: Path) -> str:
        from game.lab.edge import LabProcess

        self.stop()
        self.process = LabProcess(workspace)
        info = self.process.start()
        msg = "配置已重载，实验服务已重启"
        if info["errors"]:
            msg += "\n" + "\n".join(info["errors"])
        return msg

    def exec(self, cmd: list[str], workspace: Path, timeout: float = 15.0) -> tuple[int, str]:
        try:
            proc = subprocess.run(cmd, cwd=str(workspace), capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", timeout=timeout)
            return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
        except FileNotFoundError:
            return 127, f"命令不存在: {cmd[0]}（Windows 可用 curl，dig/openssl 请用游戏内工具 dnsquery/tlsprobe）"
        except subprocess.TimeoutExpired:
            return 124, "命令超时"


class DockerBackend:
    """Docker Compose 后端：一关一个独立 bridge 网络，玩家终端跑在 tools 容器里。"""

    name = "docker"
    label = "Docker 实验网模式（真实容器网络 + 实验 DNS）"

    def __init__(self) -> None:
        self.project = ""
        self.workspace = None

    @property
    def errors(self) -> list[str]:
        return []

    def _compose(self, *args: str, timeout: float = 120.0) -> subprocess.CompletedProcess:
        cmd = ["docker", "compose", "-p", self.project,
               "-f", str(self.workspace / "docker-compose.yml"), *args]
        env = {**__import__("os").environ, "GAME_ROOT": str(ROOT)}
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env)

    def _build_images(self) -> None:
        """首次启动构建工具/判定镜像，之后复用。"""
        for name in ("judge", "tools"):
            image = f"netops-quest-{name}:latest"
            check = subprocess.run(["docker", "image", "inspect", image],
                                   capture_output=True)
            if check.returncode != 0:
                subprocess.run(["docker", "build", "-t", image,
                                str(LABS_DIR / "_images" / name)],
                               capture_output=True, timeout=600)

    def start(self, level: dict, workspace: Path) -> dict:
        self.stop()
        self.workspace = workspace
        self.project = f"netops-quest-{level['id']}"
        from game.lab.docker_templates import ensure_template
        tpl = ensure_template(level["id"])
        if tpl:
            shutil.copytree(tpl, workspace, dirs_exist_ok=True)
        self._build_images()
        proc = self._compose("up", "-d", "--build", "--force-recreate")
        if proc.returncode != 0:
            raise RuntimeError(f"docker compose up 失败:\n{proc.stdout}\n{proc.stderr}")
        return {"backend": self.name, "label": self.label}

    def stop(self) -> None:
        if self.workspace:
            try:
                self._compose("down", "-v", "--remove-orphans", timeout=60)
            except Exception:
                pass
            self.workspace = None

    def reload(self, workspace: Path) -> str:
        services = self._services()
        actions = []
        for svc in ("edge", "backup"):
            if svc in services:
                self._compose("exec", "-T", svc, "nginx", "-s", "reload", timeout=30)
                actions.append(f"{svc} reload")
        # Corefile 是只读挂载，CoreDNS 不会自动重载，需重启容器才能读取玩家改动
        if "dns" in services:
            self._compose("restart", "dns", timeout=60)
            actions.append("dns restart")
        return "已执行 " + ", ".join(actions) if actions else "无需重载的服务"

    def _services(self) -> list[str]:
        proc = self._compose("config", "--services", timeout=30)
        if proc.returncode != 0:
            return []
        return [s for s in proc.stdout.split() if s in ("edge", "backup", "dns")]

    def exec(self, cmd: list[str], workspace: Path, timeout: float = 20.0) -> tuple[int, str]:
        proc = self._compose("exec", "-T", "tools", *cmd, timeout=timeout)
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        proc = subprocess.run(["docker", "info"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15)
        return proc.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def select_backend(prefer_docker: bool = True, level_id: str | None = None):
    """Docker 可用且该关有 Docker 模板才走容器模式，否则回退纯 Python。"""
    if prefer_docker and docker_available():
        if level_id is None:
            return DockerBackend()
        from game.lab.docker_templates import ensure_template
        if ensure_template(level_id):
            return DockerBackend()
    return PythonBackend()


def run_probe_in_lab(level_id: str, spec: dict, workspace: Path | None = None) -> dict:
    """在实验网内的 judge 容器里执行探针（黑洞 IP 等只能从网内访问）。"""
    project = f"netops-quest-{level_id}"
    workspace = workspace or (ROOT / "var" / "workspaces" / "default")
    cmd = ["docker", "compose", "-p", project, "-f", str(workspace / "docker-compose.yml"),
           "exec", "-T", "judge", "python", "/app/game/judge/runner.py",
           json.dumps(spec, ensure_ascii=False)]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    if proc.returncode != 0:
        return {"name": spec["name"], "ok": False, "checks": [],
                "evidence": {"error": proc.stderr or proc.stdout},
                "reason": f"实验网内探针执行失败：{(proc.stderr or proc.stdout)[:200]}"}
    return json.loads(proc.stdout.strip().splitlines()[-1])
# 注：部分内容可能由AI生成
