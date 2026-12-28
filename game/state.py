"""会话与 workspace 管理：一局一个目录，reset = 删掉重建。"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from game.lab.certs import CERT_DIR

ROOT = Path(__file__).resolve().parent.parent
LEVELS_DIR = ROOT / "levels"
VAR_DIR = ROOT / "var"


def load_level(level_id: str) -> dict:
    import yaml

    path = LEVELS_DIR / level_id / "level.yaml"
    if not path.exists():
        raise FileNotFoundError(f"关卡不存在: {level_id}")
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def list_levels() -> list[dict]:
    import yaml

    out = []
    for d in sorted(LEVELS_DIR.iterdir()):
        p = d / "level.yaml"
        if p.exists():
            out.append(yaml.safe_load(p.read_text(encoding="utf-8")))
    return out


def workspace_path(session: str) -> Path:
    safe = "".join(c for c in session if c.isalnum() or c in "-_") or "default"
    return VAR_DIR / "workspaces" / safe


def _safe_target(workspace: Path, rel: str) -> Path:
    """把相对路径解析到 workspace 内，拦截 ../、绝对路径与符号链接越界。"""
    p = Path(rel)
    if p.is_absolute() or ".." in p.parts:
        raise PermissionError(f"非法路径: {rel}")
    base = workspace.resolve()
    target = (base / p).resolve()
    if base not in target.parents:
        raise PermissionError("越界访问")
    return target


def create_workspace(level: dict, session: str = "default") -> Path:
    ws = workspace_path(session)
    if ws.exists():
        shutil.rmtree(ws)
    ws.mkdir(parents=True)
    for rel, content in (level.get("workspace") or {}).items():
        target = _safe_target(ws, rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    if not (ws / "lab.yaml").exists():
        (ws / "lab.yaml").write_text("edge: {}\n", encoding="utf-8")
    shutil.copytree(CERT_DIR, ws / "certs", dirs_exist_ok=True)
    (ws / "meta.json").write_text(json.dumps(
        {"level": level["id"], "session": session}, ensure_ascii=False), encoding="utf-8")
    return ws


def reset_workspace(level: dict, session: str = "default") -> Path:
    return create_workspace(level, session)


def read_config(workspace: Path) -> dict:
    import yaml

    return yaml.safe_load((workspace / "lab.yaml").read_text(encoding="utf-8")) or {}


def write_config(workspace: Path, text: str) -> None:
    (workspace / "lab.yaml").write_text(text, encoding="utf-8")


def list_files(workspace: Path) -> list[dict]:
    out = []
    for p in sorted(workspace.rglob("*")):
        if p.is_file() and "certs" not in p.parts:
            out.append({"path": str(p.relative_to(workspace)).replace("\\", "/"),
                        "size": p.stat().st_size})
    return out


def read_file(workspace: Path, rel: str) -> str:
    return _safe_target(workspace, rel).read_text(encoding="utf-8")


def write_file(workspace: Path, rel: str, text: str) -> None:
    target = _safe_target(workspace, rel)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
# 注：部分内容可能由AI生成
