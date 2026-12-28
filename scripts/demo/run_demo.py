"""自动演示：启动游戏 → 浏览器截图 → 修复第 1 关 → 验证通过 → 导出复盘。

用法：python scripts/demo/run_demo.py
产物：var/demo/*.png 与 var/demo/transcript.md（可复制到 docs/demo/）
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from game import state  # noqa: E402
from game.lab.certs import ensure_certs  # noqa: E402

OUT = ROOT / "var" / "demo"
BASE = "http://127.0.0.1:8099"


def api(path: str, method: str = "GET", payload: dict | None = None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        body = resp.read().decode()
        return json.loads(body) if body.startswith(("{", "[")) else body


def main() -> int:
    ensure_certs()
    OUT.mkdir(parents=True, exist_ok=True)
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "game.api:app",
                               "--host", "127.0.0.1", "--port", "8099", "--log-level", "warning"],
                              cwd=str(ROOT))
    try:
        for _ in range(60):
            try:
                api("/api/health")
                break
            except Exception:
                time.sleep(0.5)
        else:
            raise RuntimeError("服务未就绪")

        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1600, "height": 1000})
            page.goto(BASE)
            page.wait_for_function("document.querySelectorAll('#level-select option').length >= 5")
            page.screenshot(path=str(OUT / "01-brief.png"))

            page.select_option("#level-select", "01-host-vhost")
            page.click("#btn-start")
            page.wait_for_timeout(2500)
            page.screenshot(path=str(OUT / "02-terminal.png"))

            # 通过 UI 执行真实修复：编辑配置 → 保存 → reload
            cfg = api("/api/session/file?path=lab.yaml")
            content = cfg["content"].replace("default_vhost: alpha", "default_vhost: null")
            api("/api/session/file", "PUT", {"path": "lab.yaml", "content": content})
            api("/api/session/reload", "POST")

            page.fill("#editor", content)
            page.click("#btn-save")
            page.click("#btn-reload")
            page.wait_for_timeout(1500)
            page.click("#btn-verify")
            page.wait_for_timeout(2500)
            page.screenshot(path=str(OUT / "03-verified.png"))

            # 导出复盘
            page.click("#btn-export")
            page.wait_for_timeout(1500)
            result = api("/api/session/status")
            (OUT / "transcript.md").write_text(api("/api/session/export"), encoding="utf-8")

            # 第二幕：第 10 关，展示 429 与 retry-after 的真实证据
            page.select_option("#level-select", "10-rate-limit")
            page.click("#btn-start")
            page.wait_for_timeout(2000)
            page.click("#btn-verify")
            page.wait_for_timeout(2500)
            page.screenshot(path=str(OUT / "04-rate-limit-429.png"))
            browser.close()

        passed = result["last_result"]["passed"]
        print("演示完成，验证结果:", passed)
        print("截图与复盘已写入", OUT)
        return 0 if passed else 1
    finally:
        server.terminate()
        server.wait(timeout=10)


if __name__ == "__main__":
    raise SystemExit(main())
# 注：部分内容可能由AI生成
