"""入口：python -m game"""
from __future__ import annotations

import argparse
import ipaddress
import os
import struct
import sys
import threading
import webbrowser

import uvicorn

from game.lab.certs import ensure_certs


def main() -> None:
    if sys.version_info < (3, 12):
        print(f"需要 Python 3.12+，当前是 {sys.version.split()[0]}。")
        print("Windows 建议安装 64 位 Python 3.12 后，用 scripts/setup_env.ps1 重建环境。")
        raise SystemExit(2)
    if struct.calcsize("P") * 8 != 64:
        print("检测到 32 位 Python：依赖缺少预编译 wheel，会触发源码编译。")
        print("请改用 64 位 Python 3.12。")
        raise SystemExit(2)
    ap = argparse.ArgumentParser(description="NetOps Quest / 运维闯关")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--no-docker", action="store_true", help="强制使用纯 Python 回退后端")
    ap.add_argument("--allow-remote", action="store_true",
                    help="显式允许绑定非本机地址（无认证与会话隔离，仅限可信网络）")
    args = ap.parse_args()

    try:
        loopback = ipaddress.ip_address(args.host).is_loopback
    except ValueError:
        loopback = False
    if not loopback and not args.allow_remote:
        print(f"已拒绝绑定非本机地址 {args.host}：本服务没有认证与会话隔离。")
        print("仅在可信网络中部署时，才显式追加 --allow-remote（风险自负）。")
        raise SystemExit(2)
    if not loopback:
        os.environ["NETOPS_ALLOW_REMOTE_HOST"] = "1"
        print("警告：服务已绑定非本机地址，且无认证/授权/会话隔离，请勿暴露给不可信用户。")

    ensure_certs()
    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(f"http://{args.host}:{args.port}")).start()
    uvicorn.run("game.api:app", host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
# 注：部分内容可能由AI生成
