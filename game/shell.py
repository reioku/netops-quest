"""受限终端：白名单命令 + 游戏内真实诊断工具。

安全边界说明：这是"防手滑"的受限 shell，不是沙箱。它只允许白名单命令、
只把 workspace 作为工作目录，并拦截明显的越界写文件参数。
"""
from __future__ import annotations

import os
import shlex
import sys
import time
from pathlib import Path

from game.judge.prober import _dns_query, _cert_info
from game.lab.certs import issue_leaf

EXTERNAL = {"curl", "dig", "nslookup", "openssl", "ping", "tcpdump"}
WRITE_FLAGS = {"-o", "--output", "-D", "--dump-header", "-T", "--upload-file", "-F", "--form"}

HELP = """可用命令（真实网络工具，不是模拟输出）：
  curl / dig / nslookup / openssl / ping / tcpdump   真实命令（取决于本机是否安装）
  dnsquery <name> [--server 127.0.0.1] [--port 5353]  真实 UDP DNS 查询
  tlsprobe <host:port> [--sni 名字] [--ca certs/lab-ca.pem]  真实 TLS 握手 + 证书摘要
  issue-cert --cn <名字> --san <名字> [--san ...] --out certs/xxx.pem   用实验 CA 重签证书
  python <脚本.py> [参数]    只能运行 workspace 里的脚本（不支持 -c/-m）
  reload                    重载实验环境配置
  ls / cat <文件>           查看 workspace
  help                      本说明
提示：回退模式下 curl 需要用 --resolve 指定 IP，例如
  curl --resolve app.lab:18082:127.0.0.1 http://app.lab:18082/
"""


class Shell:
    def __init__(self, backend, workspace: Path, level: dict):
        self.backend = backend
        self.workspace = workspace
        self.level = level

    # ------------------------------------------------------------------ 入口
    def run(self, line: str) -> dict:
        line = (line or "").strip()
        if not line:
            return {"cmd": "", "rc": 0, "output": ""}
        self._log(line)
        try:
            parts = shlex.split(line, posix=(os.name != "nt"))
        except ValueError as exc:
            return {"cmd": line, "rc": 1, "output": f"解析失败: {exc}"}
        if not parts:
            return {"cmd": line, "rc": 0, "output": ""}
        name, args = parts[0], parts[1:]
        try:
            if name in ("help", "?"):
                out = HELP
            elif name == "ls":
                out = self._ls()
            elif name == "cat":
                out = self._cat(args)
            elif name == "reload":
                out = self.backend.reload(self.workspace)
            elif name == "dnsquery":
                out = self._dnsquery(args)
            elif name == "tlsprobe":
                out = self._tlsprobe(args)
            elif name == "issue-cert":
                out = self._issue_cert(args)
            elif name == "python":
                return self._python(args, line)
            elif name in EXTERNAL:
                return self._external(name, args, line)
            else:
                return {"cmd": line, "rc": 1,
                        "output": f"命令不在白名单: {name}（输入 help 查看可用命令）"}
            return {"cmd": line, "rc": 0, "output": out}
        except Exception as exc:  # 让玩家的错误操作有可读反馈
            return {"cmd": line, "rc": 1, "output": f"执行出错: {exc}"}

    def _log(self, line: str) -> None:
        with (self.workspace / "commands.log").open("a", encoding="utf-8") as fh:
            fh.write(f"[{time.strftime('%H:%M:%S')}] {line}\n")

    # -------------------------------------------------------------- 内部命令
    def _ls(self) -> str:
        rows = []
        for p in sorted(self.workspace.rglob("*")):
            if p.is_file() and "certs" not in p.parts:
                rows.append(f"{p.stat().st_size:>8}  {p.relative_to(self.workspace)}")
        return "\n".join(rows) or "(空)"

    def _cat(self, args: list[str]) -> str:
        if not args:
            return "用法: cat <文件>"
        target = (self.workspace / args[0]).resolve()
        if self.workspace.resolve() not in target.parents:
            return "只能查看 workspace 内的文件"
        if not target.is_file():
            return f"文件不存在: {args[0]}"
        return target.read_text(encoding="utf-8", errors="replace")

    def _dnsquery(self, args: list[str]) -> str:
        if not args:
            return "用法: dnsquery <name> [--server 127.0.0.1] [--port 5353]"
        name = args[0]
        server, port = "127.0.0.1", 5353
        i = 1
        while i < len(args):
            if args[i] == "--server" and i + 1 < len(args):
                server = args[i + 1]; i += 2
            elif args[i] == "--port" and i + 1 < len(args):
                port = int(args[i + 1]); i += 2
            else:
                i += 1
        parsed = _dns_query(server, port, name, 3.0)
        answers = [f"{ip} (ttl={ttl})" for ip, ttl in parsed["a"]]
        answers += [f"CNAME → {c}" for c in parsed["cname"]]
        return (f"; {name} -> {'; '.join(answers) if answers else 'NXDOMAIN/无应答'}\n"
                f"; server={server}:{port} type=A")

    def _tlsprobe(self, args: list[str]) -> str:
        if not args:
            return "用法: tlsprobe <host:port> [--sni 名字] [--ca certs/lab-ca.pem]"
        hostport = args[0]
        sni = None
        ca = None
        i = 1
        while i < len(args):
            if args[i] == "--sni" and i + 1 < len(args):
                sni = args[i + 1]; i += 2
            elif args[i] == "--ca" and i + 1 < len(args):
                ca = self.workspace / args[i + 1]; i += 2
            else:
                i += 1
        host, _, port = hostport.partition(":")
        port = int(port or 443)
        import ssl

        out = [f"connecting to {host}:{port} (SNI={sni or host})"]
        try:
            import socket

            ctx = ssl.create_default_context(cafile=str(ca) if ca and ca.exists() else None)
            ctx_sock = ctx.wrap_socket(socket.create_connection((host, port), timeout=5),
                                       server_hostname=sni or host)
            der = ctx_sock.getpeercert(binary_form=True)
            info = _cert_info(der) if der else {}
            out.append("TLS 握手成功（证书校验通过）")
            out.append(f"  CN={info.get('subject_cn')} SAN={info.get('san')}")
            out.append(f"  issuer={info.get('issuer')} not_after={info.get('not_after')}")
            ctx_sock.close()
        except Exception as exc:
            out.append(f"TLS 握手/校验失败: {exc}")
            try:
                ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
                raw = __import__("socket").create_connection((host, port), timeout=5)
                s = ctx.wrap_socket(raw, server_hostname=sni or host)
                der = s.getpeercert(binary_form=True)
                info = _cert_info(der) if der else {}
                out.append("（不校验模式抓到的证书，用于归因）")
                out.append(f"  CN={info.get('subject_cn')} SAN={info.get('san')}")
                out.append(f"  issuer={info.get('issuer')} not_after={info.get('not_after')}")
                s.close()
            except Exception as exc2:
                out.append(f"抓取证书也失败: {exc2}")
        return "\n".join(out)

    def _issue_cert(self, args: list[str]) -> str:
        cn, sans, out = None, [], None
        i = 0
        while i < len(args):
            if args[i] == "--cn" and i + 1 < len(args):
                cn = args[i + 1]; i += 2
            elif args[i] == "--san" and i + 1 < len(args):
                sans.append(args[i + 1]); i += 2
            elif args[i] == "--out" and i + 1 < len(args):
                out = args[i + 1]; i += 2
            else:
                i += 1
        if not cn or not out:
            return "用法: issue-cert --cn <名字> --san <名字> [--san ...] --out certs/xxx.pem"
        if not sans:
            sans = [cn]
        from game import state
        cert = state._safe_target(self.workspace, out)
        key = cert.with_name(cert.stem + "-key.pem")
        cert.parent.mkdir(parents=True, exist_ok=True)
        issue_leaf(cn, sans, cert, key)
        return (f"已签发证书: {out}\n  CN={cn} SAN={sans}\n"
                f"  由实验 CA 签发，可被 certs/lab-ca.pem 校验")

    def _python(self, args: list[str], line: str) -> dict:
        """只允许运行 workspace 内的脚本，禁止 -c/-m 等任意代码执行。"""
        if not args or args[0].startswith("-"):
            return {"cmd": line, "rc": 1,
                    "output": "只允许: python <workspace 内的脚本.py> [参数]"}
        script = (self.workspace / args[0]).resolve()
        if self.workspace.resolve() not in script.parents or script.suffix != ".py":
            return {"cmd": line, "rc": 1, "output": "只能运行 workspace 里的 .py 脚本"}
        if not script.is_file():
            return {"cmd": line, "rc": 1, "output": f"脚本不存在: {args[0]}"}
        interpreter = "python3" if getattr(self.backend, "name", "") == "docker" else sys.executable
        rc, output = self.backend.exec([interpreter, *args], self.workspace)
        return {"cmd": line, "rc": rc, "output": output or "(无输出)"}

    # -------------------------------------------------------------- 外部命令
    def _external(self, name: str, args: list[str], line: str) -> dict:
        bad = self._suspicious_args(args)
        if bad:
            return {"cmd": line, "rc": 1, "output": f"参数被拒绝: {bad}"}
        rc, output = self.backend.exec([name, *args], self.workspace)
        return {"cmd": line, "rc": rc, "output": output or "(无输出)"}

    def _write_target_outside(self, target: str) -> bool:
        """判断写文件目标是否越出 workspace（含绝对路径、盘符、UNC、.. 穿越、符号链接）。"""
        if not target or target.startswith(("/", "\\")) or ":" in target[:3]:
            return True
        try:
            resolved = (self.workspace / target).resolve()
            return self.workspace.resolve() not in resolved.parents
        except OSError:
            return True

    def _suspicious_args(self, args: list[str]) -> str | None:
        for i, a in enumerate(args):
            if "file://" in a.lower():
                return f"{a}（不允许读取本地 file:// 地址）"
            if a.startswith("--") and "=" in a:
                flag, target = a.split("=", 1)
                if flag in WRITE_FLAGS and self._write_target_outside(target):
                    return f"{flag}={target}（只允许写入 workspace 相对路径）"
            elif a in WRITE_FLAGS and i + 1 < len(args):
                target = args[i + 1]
                if self._write_target_outside(target):
                    return f"{a} {target}（只允许写入 workspace 相对路径）"
            elif len(a) > 2 and a.startswith("-") and not a.startswith("--") and a[1] in "oDTF":
                # curl 合并短参数形态，例如 -o C:/x.txt 的 -oC:/x.txt
                if self._write_target_outside(a[2:]):
                    return f"{a[:2]} {a[2:]}（只允许写入 workspace 相对路径）"
            if a.startswith("@") and ".." in a:
                return a
        return None
# 注：部分内容可能由AI生成
