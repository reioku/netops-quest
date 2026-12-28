"""控制面：FastAPI。一局一个会话，所有判定走真实探针。"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from game.judge.verdict import judge_level, render_markdown
from game.lab.backend import DockerBackend, PythonBackend, docker_available, select_backend
from game.shell import Shell
from game import state

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"

app = FastAPI(title="NetOps Quest", version="0.1.0")

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "testserver"}


@app.middleware("http")
async def _local_host_guard(request, call_next):
    """拒绝 DNS rebinding 等伪造 Host 头的跨站访问（仅本机域名允许）。"""
    if os.environ.get("NETOPS_ALLOW_REMOTE_HOST") == "1":
        return await call_next(request)
    raw = (request.headers.get("host") or "").lower().strip()
    host = raw[1:].split("]", 1)[0] if raw.startswith("[") else raw.split(":", 1)[0]
    if host not in LOCAL_HOSTS:
        return PlainTextResponse("仅允许本机访问（Host 校验失败）", status_code=403)
    return await call_next(request)


class Session:
    def __init__(self) -> None:
        self.lock = __import__("threading").Lock()
        self.level: dict | None = None
        self.workspace: Path | None = None
        self.backend = None
        self.backend_name = "none"
        self.hints_used = 0
        self.attempts = 0
        self.started_at = 0.0
        self.last_result: dict | None = None
        self.errors: list[str] = []

    def elapsed(self) -> int:
        return int(time.time() - self.started_at) if self.started_at else 0


SESSION = Session()


class StartRequest(BaseModel):
    level_id: str
    prefer_docker: bool = True


class FileRequest(BaseModel):
    path: str
    content: str


def _require_session():
    if SESSION.level is None:
        raise HTTPException(400, "尚未开始关卡，请先调用 /api/session/start")
    return SESSION


@app.get("/api/health")
def health():
    return {"ok": True, "docker": docker_available()}


@app.get("/api/levels")
def levels():
    return {"levels": state.list_levels(), "docker": docker_available()}


@app.post("/api/session/start")
def start(req: StartRequest):
    with SESSION.lock:
        try:
            if SESSION.backend:
                SESSION.backend.stop()
            level = state.load_level(req.level_id)
            workspace = state.create_workspace(level)
            backend = select_backend(req.prefer_docker, level["id"])
            info = backend.start(level, workspace)
            SESSION.level = level
            SESSION.workspace = workspace
            SESSION.backend = backend
            SESSION.backend_name = info["backend"]
            SESSION.errors = info.get("errors", [])
            SESSION.hints_used = 0
            SESSION.attempts = 0
            SESSION.started_at = time.time()
            SESSION.last_result = None
            return _status()
        except HTTPException:
            raise
        except Exception as exc:
            traceback.print_exc()
            raise HTTPException(500, f"启动实验环境失败：{exc or type(exc).__name__}")


@app.post("/api/session/reset")
def reset():
    with SESSION.lock:
        try:
            s = _require_session()
            if s.backend:
                s.backend.stop()
            workspace = state.reset_workspace(s.level)
            info = s.backend.start(s.level, workspace)
            s.workspace = workspace
            s.errors = info.get("errors", [])
            s.hints_used = 0
            s.attempts = 0
            s.started_at = time.time()
            s.last_result = None
            return _status()
        except HTTPException:
            raise
        except Exception as exc:
            traceback.print_exc()
            raise HTTPException(500, f"重载实验环境失败：{exc or type(exc).__name__}")


@app.get("/api/session/status")
def status():
    return _status()


def _status() -> dict:
    s = SESSION
    return {
        "level": s.level,
        "backend": s.backend_name,
        "backend_label": getattr(s.backend, "label", ""),
        "workspace": str(s.workspace) if s.workspace else None,
        "files": state.list_files(s.workspace) if s.workspace else [],
        "hints_used": s.hints_used,
        "attempts": s.attempts,
        "elapsed": s.elapsed(),
        "errors": s.errors,
        "last_result": s.last_result,
    }


@app.get("/api/session/hints")
def hints():
    s = _require_session()
    return {"total": 3, "used": s.hints_used,
            "hints": s.level["hints"][: s.hints_used]}


@app.post("/api/session/hint")
def hint():
    with SESSION.lock:
        s = _require_session()
        if s.hints_used >= 3:
            return {"hint": s.level["hints"][2], "used": 3, "last": True}
        s.hints_used += 1
        return {"hint": s.level["hints"][s.hints_used - 1],
                "used": s.hints_used, "last": s.hints_used == 3}


@app.post("/api/session/verify")
def verify():
    with SESSION.lock:
        s = _require_session()
        s.attempts += 1
        result = judge_level(s.level, s.workspace, s.backend_name,
                             hints_used=s.hints_used, attempts=s.attempts)
        s.last_result = result
        return result


@app.get("/api/session/files")
def files():
    s = _require_session()
    return {"files": state.list_files(s.workspace)}


@app.get("/api/session/file")
def get_file(path: str):
    s = _require_session()
    try:
        return {"path": path, "content": state.read_file(s.workspace, path)}
    except (PermissionError, FileNotFoundError) as exc:
        raise HTTPException(404, str(exc))


@app.put("/api/session/file")
def put_file(req: FileRequest):
    s = _require_session()
    try:
        state.write_file(s.workspace, req.path, req.content)
        return {"ok": True, "hint": "已保存。执行 reload 让实验服务重新加载配置。"}
    except PermissionError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/session/reload")
def reload():
    s = _require_session()
    output = s.backend.reload(s.workspace)
    s.errors = list(getattr(s.backend, "errors", []) or [])
    return {"output": output, "errors": s.errors}


@app.get("/api/session/export")
def export():
    s = _require_session()
    if not s.last_result:
        raise HTTPException(400, "还没有验证结果")
    md = render_markdown(s.level, s.last_result)
    return PlainTextResponse(md, media_type="text/markdown; charset=utf-8",
                             headers={"Content-Disposition":
                                      f'attachment; filename="{s.level["id"]}-debrief.md"'})


@app.get("/api/session/browser")
def open_browser():
    """用隔离配置的 Edge/Chrome 打开实验域名（不改系统 hosts）。"""
    s = _require_session()
    hosts = sorted({p.get("host") for p in s.level["success"]["probes"] if p.get("host")})
    rules = ", ".join(f"MAP {h} 127.0.0.1" for h in hosts)
    profile = str(ROOT / "var" / "browser-profile")
    Path(profile).mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        cmd = ["cmd", "/c", "start", "", "msedge",
               f"--user-data-dir={profile}", f"--host-resolver-rules={rules}",
               "--no-first-run", hosts[0] if hosts else "about:blank"]
    elif sys.platform == "darwin":
        cmd = ["open", "-a", "Google Chrome", "--args",
               f"--user-data-dir={profile}", f"--host-resolver-rules={rules}"]
    else:
        cmd = ["xdg-open", hosts[0] if hosts else "about:blank"]
    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as exc:
        raise HTTPException(500, f"无法启动浏览器: {exc}")
    return {"launched": True, "hosts": hosts, "rules": rules,
            "note": "浏览器使用独立配置目录和 --host-resolver-rules，不修改系统 hosts。"}


@app.websocket("/ws/terminal")
async def terminal(ws: WebSocket):
    # 跨站 WebSocket 防护：只接受本机页面发起的升级请求。
    # Origin 缺省（非浏览器本地客户端）放行；跨站 Origin 在握手前拒绝。
    origin = ws.headers.get("origin")
    if origin:
        host = (urlparse(origin).hostname or "").lower()
        if host not in {"127.0.0.1", "localhost", "::1"}:
            await ws.close(code=1008)
            return
    await ws.accept()
    if SESSION.level is None:
        await ws.send_text("尚未开始关卡")
        await ws.close()
        return
    shell = Shell(SESSION.backend, SESSION.workspace, SESSION.level)
    await ws.send_text("实验终端已连接。输入 help 查看可用命令。\n")
    try:
        while True:
            line = await ws.receive_text()
            result = await run_in_threadpool(shell.run, line)
            await ws.send_text(json.dumps(result, ensure_ascii=False))
    except WebSocketDisconnect:
        return


app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
