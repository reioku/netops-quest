"""把仓库拆成三个可独立打包的交付包（每个远小于 100 个文件）。

用法：python scripts/make_release.py
产物：<仓库上级目录>/netops-quest-core/、netops-quest-levels/、netops-quest-docs/
（历史分卷脚本；当前仓库为单仓库，正常发布直接下载整个仓库即可）

组装方式：把三个目录里的内容按原相对路径合并到同一个文件夹即可。
"""
from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT.parent

PARTS = {
    "netops-quest-core": {
        "README.md", "pyproject.toml", "requirements.txt", "requirements-dev.txt",
        ".gitignore", "game", "web", "tests", "scripts", "projects",
    },
    "netops-quest-levels": {"levels", "labs", "certs"},
    "netops-quest-docs": {"docs"},
}

ASSEMBLY = """# 组装说明

三个包按相对路径合并到同一个目录即可得到完整仓库：

```
netops-quest-core/    引擎、界面、测试、脚本
netops-quest-levels/  33 个关卡、Docker 镜像定义、实验证书
netops-quest-docs/    文档与演示截图
```

组装后：

```bash
python -m pip install -r requirements.txt
python scripts/verify_all.py     # 一键自检
python -m game
```

注意：`levels/`、`labs/`、`certs/` 必须和 `game/`、`web/` 在同一层。
证书由 `python scripts/ensure_certs.py` 在本地生成，私钥不随发布包分发。
"""


def copy_tree(src: Path, dst: Path) -> int:
    count = 0
    for item in src.rglob("*"):
        if item.is_dir():
            continue
        if any(part in {"__pycache__", ".pytest_cache", "var", ".git"} for part in item.parts):
            continue
        if item.suffix == ".pyc":
            continue
        target = dst / item.relative_to(src)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, target)
        count += 1
    return count


def main() -> int:
    for name, entries in PARTS.items():
        dst = OUT / name
        if dst.exists():
            shutil.rmtree(dst)
        dst.mkdir(parents=True)
        total = 0
        for entry in sorted(entries):
            src = ROOT / entry
            if src.is_dir():
                total += copy_tree(src, dst / entry)
            elif src.exists():
                shutil.copy2(src, dst / entry)
                total += 1
        if name == "netops-quest-core":
            (dst / "ASSEMBLY.md").write_text(ASSEMBLY, encoding="utf-8")
            total += 1
        print(f"{name}: {total} 个文件")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
# 注：部分内容可能由AI生成
