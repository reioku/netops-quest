"""实验环境里的真实网络服务。

包含：Host 分流 HTTP、SNI 分流 HTTPS、反向代理（带超时/限流）、
权威 DNS（支持每条记录 TTL）、正向代理（CONNECT 隧道）、遗留服务。

全部跑在 127.0.0.1，真实 TCP/TLS/HTTP，不做任何输出模拟。
"""
from __future__ import annotations

import http.client
import json
import socket
import socketserver
import ssl
import struct
import threading
import urllib.parse
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".json": "application/json",
}
DEFAULT_TTL = 30


# --------------------------------------------------------------------------- DNS
def _encode_name(name: str) -> bytes:
    out = b""
    for part in name.rstrip(".").split("."):
        raw = part.encode()
        out += bytes([len(raw)]) + raw
    return out + b"\x00"


def _decode_name(data: bytes, offset: int) -> tuple[str, int]:
    labels: list[str] = []
    while True:
        length = data[offset]
        if length == 0:
            offset += 1
            break
        if length & 0xC0:
            offset += 2
            break
        labels.append(data[offset + 1 : offset + 1 + length].decode(errors="replace"))
        offset += 1 + length
    return ".".join(labels), offset


class DNSServer(threading.Thread):
    """极简权威 DNS：回答 A 记录，支持每条记录自己的 TTL。"""

    def __init__(self, listen: str, records: dict[str, Any], axfr_allowed: bool = False):
        super().__init__(daemon=True, name="lab-dns")
        self.axfr_allowed = axfr_allowed
        self.host, port = listen.split(":")
        self.port = int(port)
        # 每条记录: {"ips": [...], "ttl": n} 或 {"cname": "target", "ttl": n}
        self.records: dict[str, dict] = {}
        for name, value in (records or {}).items():
            if isinstance(value, dict):
                entry = dict(value)
                entry.setdefault("ttl", DEFAULT_TTL)
                entry.setdefault("ips", [])
                self.records[name.lower()] = entry
            else:
                self.records[name.lower()] = {"ips": list(value), "ttl": DEFAULT_TTL}
        self._sock: socket.socket | None = None
        self._tcp_sock: socket.socket | None = None
        self._halt = threading.Event()
        self._bound = threading.Event()

    def wait_ready(self, timeout: float = 3.0) -> None:
        """阻塞到 UDP 端口完成绑定，避免 reload 后立刻查询打空。"""
        self._bound.wait(timeout)

    def run(self) -> None:
        threading.Thread(target=self._serve_tcp, daemon=True, name="lab-dns-tcp").start()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.host, self.port))
        sock.settimeout(0.5)
        self._sock = sock
        self._bound.set()
        while not self._halt.is_set():
            try:
                data, addr = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                sock.sendto(self._answer(data), addr)
            except Exception:
                pass
        sock.close()

    def _serve_tcp(self) -> None:
        """TCP 上的 DNS：用于 AXFR 区域传送（默认必须拒绝）。"""
        try:
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind((self.host, self.port))
            srv.listen(8)
            srv.settimeout(0.5)
        except OSError:
            return
        self._tcp_sock = srv
        while not self._halt.is_set():
            try:
                conn, _addr = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._tcp_client, args=(conn,), daemon=True).start()
        srv.close()

    def _tcp_client(self, conn: socket.socket) -> None:
        try:
            conn.settimeout(3)
            header = conn.recv(2)
            if len(header) < 2:
                return
            length = struct.unpack("!H", header)[0]
            data = b""
            while len(data) < length:
                chunk = conn.recv(length - len(data))
                if not chunk:
                    break
                data += chunk
            if data:
                answer = self._answer(data)
                conn.sendall(struct.pack("!H", len(answer)) + answer)
        except OSError:
            pass
        finally:
            conn.close()

    def stop(self) -> None:
        self._halt.set()
        if self._tcp_sock:
            try:
                self._tcp_sock.close()
            except OSError:
                pass
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
        self.join(timeout=3)

    def _answer(self, query: bytes) -> bytes:
        if len(query) < 12:
            return b""
        qid, _flags, _qd, _an, _ns, _ar = struct.unpack("!HHHHHH", query[:12])
        qname, off = _decode_name(query, 12)
        qtype, qclass = struct.unpack("!HH", query[off : off + 4])
        record = self.records.get(qname.lower()) or {}
        ips = record.get("ips", [])
        cname = record.get("cname")
        ns_names = record.get("ns", [])
        ttl = int(record.get("ttl", DEFAULT_TTL))
        question = _encode_name(qname) + struct.pack("!HH", qtype, qclass)

        if qtype == 252:  # AXFR
            if not self.axfr_allowed:
                header = struct.pack("!HHHHHH", qid, 0x8185, 1, 0, 0, 0)
                return header + question
            entries = []
            for name, rec in self.records.items():
                if name == qname.lower() or name.endswith("." + qname.lower()):
                    for ip in rec.get("ips", []):
                        entries.append((name, 1, socket.inet_aton(ip)))
                    for ns in rec.get("ns", []):
                        entries.append((name, 2, _encode_name(ns)))
            answers = b""
            for name, rtype, rdata in entries:
                encoded_name = _encode_name(name)
                answers += (encoded_name + struct.pack("!HHIH", rtype, 1, ttl, len(rdata))
                            + rdata)
            header = struct.pack("!HHHHHH", qid, 0x8180, 1, len(entries), 0, 0)
            return header + question + answers

        if qtype == 2 and ns_names:  # NS 查询
            answers = b""
            for ns in ns_names:
                encoded = _encode_name(ns)
                answers += b"\xc0\x0c" + struct.pack("!HHIH", 2, 1, ttl, len(encoded)) + encoded
            header = struct.pack("!HHHHHH", qid, 0x8180, 1, len(ns_names), 0, 0)
            return header + question + answers

        count = len(ips) + (1 if cname else 0)
        header = struct.pack("!HHHHHH", qid, 0x8180 if count else 0x8183, 1, count, 0, 0)
        answers = b""
        for ip in ips:
            answers += (b"\xc0\x0c" + struct.pack("!HHIH", 1, 1, ttl, 4)
                        + socket.inet_aton(ip))
        if cname:
            encoded = _encode_name(cname)
            answers += b"\xc0\x0c" + struct.pack("!HHIH", 5, 1, ttl, len(encoded)) + encoded
        return header + question + answers


# --------------------------------------------------------------------------- 限流
class RateLimiter:
    """固定窗口限流：同一客户端 IP 在窗口内超过 limit 就 429。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state: dict[tuple[str, str], tuple[float, int]] = {}

    def allow(self, key: str, ip: str, limit: int, per_seconds: int) -> tuple[bool, int]:
        now = time.monotonic()
        with self._lock:
            window, count = self._state.get((key, ip), (now, 0))
            if now - window >= per_seconds:
                window, count = now, 0
            count += 1
            self._state[(key, ip)] = (window, count)
            remaining = max(1, int(per_seconds - (now - window)) + 1)
            return count <= limit, remaining


# --------------------------------------------------------------------------- HTTP
def load_config(workspace: Path) -> dict[str, Any]:
    import yaml

    return yaml.safe_load((workspace / "lab.yaml").read_text(encoding="utf-8")) or {}


def _route(cfg: dict, host: str) -> tuple[str | None, dict]:
    """按 Host（去掉端口）选虚拟主机，返回 (vhost 名, vhost 配置)。"""
    host = (host or "").split(":")[0].lower()
    edge = cfg.get("edge", {}) or {}
    for section in ("http", "https"):
        block = edge.get(section, {}) or {}
        vhosts = block.get("vhosts", {}) or {}
        for name, vh in vhosts.items():
            names = [str(n).lower() for n in (vh.get("server_names") or [])]
            if host in names:
                return name, vh
    # 默认站点：先 http 再 https
    for section in ("http", "https"):
        block = edge.get(section, {}) or {}
        default = block.get("default_vhost")
        vhosts = block.get("vhosts", {}) or {}
        if default and default in vhosts:
            return default, vhosts[default]
    return None, {}


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "NetOpsLab/1.0"
    workspace: Path = Path(".")
    config: dict = {}
    limiter: RateLimiter | None = None

    def log_message(self, fmt: str, *args: Any) -> None:
        pass

    def handle_one_request(self) -> None:
        try:
            super().handle_one_request()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True

    def do_GET(self) -> None:
        self._serve()

    def do_HEAD(self) -> None:
        self._serve(head=True)

    def do_POST(self) -> None:
        self._serve()

    def _serve(self, head: bool = False) -> None:
        host = self.headers.get("Host", "")
        name, vh = _route(self.config, host)
        if not name:
            self._send(404, b"DEFAULT 404: no vhost matched this Host header\n",
                       "text/plain; charset=utf-8", head)
            return
        limit_cfg = vh.get("rate_limit") or {}
        if limit_cfg and self.limiter:
            allowed, retry_after = self.limiter.allow(
                name, self.client_address[0],
                int(limit_cfg.get("limit", 100)), int(limit_cfg.get("per_seconds", 60)))
            if not allowed:
                self._send(429, b'{"error":"rate limited"}\n', "application/json", head,
                           extra={"Retry-After": str(retry_after),
                                  "x-reject-reason": "rate-limit",
                                  "x-request-id": f"req-{int(time.time() * 1000)}"})
                return
        extra = self._cors_headers(vh)
        cookie = vh.get("cookie") or {}
        if cookie:
            value = f"{cookie.get('name', 'SESSION')}=abc123; Path=/; HttpOnly"
            if cookie.get("secure"):
                value += "; Secure"
            if cookie.get("same_site"):
                value += f"; SameSite={cookie['same_site']}"
            extra["Set-Cookie"] = value
        for header, header_value in (vh.get("headers") or {}).items():
            extra[header] = header_value
        if vh.get("app"):
            from game.lab.appsec import handle_app
            return handle_app(self, vh, head, extra)
        if vh.get("ai_gateway"):
            return self._ai_gateway(vh, head)
        if vh.get("mcp"):
            return self._mcp(vh, head)
        if vh.get("fetcher"):
            return self._fetcher(vh, head)
        if vh.get("zombie"):
            # 故障模式：TLS 握手成功，但应用层一个字节都不回（僵尸端点）
            try:
                time.sleep(0.2)
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.connection.close()
            return
        if vh.get("proxy_to"):
            self._proxy(vh, head)
            return
        root = (self.workspace / vh.get("root", "")).resolve()
        path = self.path.split("?", 1)[0]
        if vh.get("password_reset") and path == "/reset":
            link_host = vh.get("canonical_host") or self.headers.get("Host", "")
            body = (f'<a href="http://{link_host}/reset?token=secret-token-123">'
                    f'reset your password</a>\n').encode()
            self._send(200, body, "text/html; charset=utf-8", head, extra=extra)
            return
        if vh.get("unsafe_path_join"):
            # 故障模式：不做路径规范化与包含检查，允许 ../ 逃逸
            target = root / path.lstrip("/")
            if not target.is_file():
                self._send(404, b"404 not found\n", "text/plain; charset=utf-8", head,
                           extra=extra)
                return
        else:
            target = root / "index.html" if path in ("/", "") else root / path.lstrip("/")
            if not target.is_file() or root not in target.resolve().parents:
                self._send(404, b"404 not found\n", "text/plain; charset=utf-8", head,
                           extra=extra)
                return
        delay = float(vh.get("delay", 0) or 0)
        if delay:
            time.sleep(delay)
        body = target.read_bytes()
        ctype = CONTENT_TYPES.get(target.suffix, "application/octet-stream")
        self._send(200, body, ctype, head, extra=extra)

    def _read_json_body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
            return json.loads(raw.decode("utf-8")) if raw else {}
        except (ValueError, OSError):
            return {}

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode()
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def _ai_gateway(self, vh: dict, head: bool) -> None:
        """AI 网关：/v1/chat 必须鉴权，密钥不能出现在响应里。"""
        cfg = vh["ai_gateway"]
        if self.path.split("?", 1)[0] != "/v1/chat":
            self._send_json(404, {"error": "not found"})
            return
        if cfg.get("auth_required"):
            auth = self.headers.get("Authorization", "")
            token = auth[7:] if auth.startswith("Bearer ") else ""
            if token not in (cfg.get("api_keys") or ["sk-lab-123"]):
                self._send_json(401, {"error": "missing or invalid api key"})
                return
        self._send_json(200, {"model": cfg.get("model", "lab-1"),
                              "reply": "ok", "usage": {"tokens": 12}})

    def _mcp(self, vh: dict, head: bool) -> None:
        """最小 MCP（JSON-RPC over HTTP）：鉴权 + 工具白名单。"""
        cfg = vh["mcp"]
        if self.path.split("?", 1)[0] != "/mcp":
            self._send_json(404, {"error": "not found"})
            return
        if cfg.get("auth_required"):
            expected = f"Bearer {cfg.get('token', 'mcp-lab-token')}"
            if self.headers.get("Authorization", "") != expected:
                self._send_json(401, {"error": "missing or invalid token"})
                return
        message = self._read_json_body()
        method = message.get("method")
        if method == "tools/list":
            self._send_json(200, {"tools": list(cfg.get("tools", []))})
            return
        if method == "tools/call":
            name = (message.get("params") or {}).get("name")
            if name not in (cfg.get("tools") or []):
                self._send_json(403, {"error": f"tool not allowed: {name}"})
                return
            self._send_json(200, {"status": "ok", "tool": name})
            return
        self._send_json(400, {"error": f"unknown method: {method}"})

    def _fetcher(self, vh: dict, head: bool) -> None:
        """抓取器：只允许白名单主机，防止 SSRF 打内网。"""
        cfg = vh["fetcher"]
        if self.path.split("?", 1)[0] != "/fetch":
            self._send_json(404, {"error": "not found"})
            return
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        url = (query.get("url") or [""])[0]
        if not url:
            self._send_json(400, {"error": "missing url"})
            return
        target = urllib.parse.urlparse(url)
        host = target.hostname or ""
        if host not in (cfg.get("allowed_hosts") or []):
            self._send_json(403, {"error": f"host not allowed: {host}"})
            return
        try:
            conn = http.client.HTTPConnection(host, target.port or 80, timeout=5)
            conn.request("GET", target.path or "/",
                         headers={"Host": f"{host}:{target.port or 80}"})
            resp = conn.getresponse()
            body = resp.read().decode(errors="replace")
            conn.close()
        except OSError as exc:
            self._send_json(502, {"error": str(exc)})
            return
        self._send_json(200, {"status": resp.status, "body": body[:500]})

    def _cors_headers(self, vh: dict) -> dict:
        cors = vh.get("cors") or {}
        origin = self.headers.get("Origin")
        if not origin:
            return {}
        if cors.get("reflect_origin"):
            # 故障模式：反射任意 Origin 并允许携带凭据
            headers = {"Access-Control-Allow-Origin": origin, "Vary": "Origin"}
            if cors.get("allow_credentials"):
                headers["Access-Control-Allow-Credentials"] = "true"
            return headers
        allow = cors.get("allow_origins") or []
        if origin in allow:
            headers = {"Access-Control-Allow-Origin": origin, "Vary": "Origin"}
            if cors.get("allow_credentials"):
                headers["Access-Control-Allow-Credentials"] = "true"
            return headers
        return {}

    def _proxy(self, vh: dict, head: bool) -> None:
        upstream = (self.config.get("upstreams") or {}).get(vh.get("proxy_to"), {})
        listen = upstream.get("listen")
        timeout = float((self.config.get("edge", {}).get("http", {}) or {})
                        .get("proxy_timeout", 5))
        if not listen:
            self._send(502, b"502 bad gateway: upstream not configured\n",
                       "text/plain; charset=utf-8", head)
            return
        host, port = listen.split(":")
        try:
            conn = http.client.HTTPConnection(host, int(port), timeout=timeout)
            conn.request("GET", self.path, headers={"Host": f"{host}:{port}"})
            resp = conn.getresponse()
            body = resp.read()
            self.send_response(resp.status)
            self.send_header("Content-Type",
                             resp.getheader("Content-Type", "application/octet-stream"))
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if not head:
                self.wfile.write(body)
            conn.close()
        except OSError as exc:
            status = 504 if "timed out" in str(exc).lower() else 502
            label = "504 gateway timeout" if status == 504 else "502 bad gateway"
            self._send(status, f"{label}: {exc}\n".encode(),
                       "text/plain; charset=utf-8", head)

    def _send(self, status: int, body: bytes, ctype: str, head: bool = False,
              extra: dict | None = None) -> None:
        try:
            self._send_inner(status, body, ctype, head, extra)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def _send_inner(self, status: int, body: bytes, ctype: str, head: bool = False,
                    extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if not head:
            self.wfile.write(body)


class EdgeServer:
    """一个监听端口 = 一台边缘服务器（HTTP 或 HTTPS+SNI）。"""

    def __init__(self, listen: str, workspace: Path, config: dict, https: bool = False,
                 label: str = "edge"):
        self.workspace = workspace
        self.config = config
        self.https = https
        self.label = label
        self.host, port = listen.split(":")
        self.port = int(port)
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.error: str | None = None
        self._ctx = self._build_context() if https else None

    def _build_context(self) -> ssl.SSLContext:
        sni_map = (self.config.get("edge", {}).get("https", {}) or {}).get("sni", {}) or {}
        contexts: dict[str, ssl.SSLContext] = {}
        for name, entry in sni_map.items():
            cert = self.workspace / entry["cert"]
            key = self.workspace / entry["key"]
            if not cert.exists() or not key.exists():
                continue
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(cert, key)
            contexts[name.lower()] = ctx
        if not contexts:
            raise RuntimeError("https 配置里没有任何可用证书")
        default = next(iter(contexts.values()))

        def sni_callback(sslobj: ssl.SSLObject, server_name: str | None, _ctx):
            sslobj.context = contexts.get((server_name or "").lower(), default)
            return None

        default.sni_callback = sni_callback
        return default

    def start(self) -> None:
        handler = type("BoundHandler", (_Handler,), {
            "workspace": self.workspace,
            "config": self.config,
            "limiter": self.config.get("_limiter"),
        })

        class _Server(ThreadingHTTPServer):
            daemon_threads = True
            allow_reuse_address = True

            def get_request(self):
                sock, addr = self.socket.accept()
                if self._ssl_ctx:
                    sock = self._ssl_ctx.wrap_socket(sock, server_side=True)
                return sock, addr

        try:
            srv = _Server((self.host, self.port), handler)
        except OSError as exc:
            self.error = f"{self.label} 监听 {self.host}:{self.port} 失败：{exc}"
            return
        srv._ssl_ctx = self._ctx
        self._server = srv
        self._thread = threading.Thread(target=srv.serve_forever, daemon=True,
                                       name=f"{self.label}-{self.port}")
        self._thread.start()

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread:
            self._thread.join(timeout=3)
            self._thread = None


# --------------------------------------------------------------------- 正向代理
class _ProxyHandler(socketserver.StreamRequestHandler):
    """正向代理：支持 CONNECT 隧道与普通 HTTP 转发，ACL 按 CONNECT 目标主机放行。"""

    def handle(self) -> None:
        try:
            first = self.rfile.readline().decode("utf-8", "replace").strip()
            if not first:
                return
            headers: dict[str, str] = {}
            while True:
                line = self.rfile.readline().decode("utf-8", "replace").strip()
                if not line:
                    break
                if ":" in line:
                    k, v = line.split(":", 1)
                    headers[k.strip().lower()] = v.strip()
            parts = first.split()
            method, target = parts[0], parts[1]
            if method.upper() == "CONNECT":
                self._connect(target)
            else:
                self._plain_http(method, target, headers)
        except OSError:
            pass

    def _connect(self, target: str) -> None:
        host, _, port = target.rpartition(":")
        port = int(port or 443)
        allowed = self.server.allowed_connect  # type: ignore[attr-defined]
        mode = getattr(self.server, "match", "exact")
        if mode == "suffix":
            # 故障模式：后缀匹配，evil-backend.lab 也会命中 backend.lab
            permitted = any(host == a or host.endswith(a) for a in allowed)
        else:
            permitted = host in allowed
        if not permitted:
            body = b'{"error":"connect denied"}\n'
            self.wfile.write(b"HTTP/1.1 403 Forbidden\r\n"
                             b"Content-Type: application/json\r\n"
                             + f"Content-Length: {len(body)}\r\n".encode()
                             + b"Connection: close\r\n\r\n" + body)
            return
        address = host
        if host in getattr(self.server, "blocked_hosts", []):
            body = b'{"error":"blocked by policy"}\n'
            self.wfile.write(b"HTTP/1.1 403 Forbidden\r\n"
                             + f"Content-Length: {len(body)}\r\n".encode()
                             + b"Connection: close\r\n\r\n" + body)
            return
        dns = getattr(self.server, "dns", None)
        if dns and not host.replace(".", "").isdigit():
            dns_host, _, dns_port = dns.partition(":")
            resolved = _dns_lookup(dns_host, int(dns_port or 53), host)
            if resolved:
                address = resolved
        try:
            upstream = socket.create_connection((address, port), timeout=5)
        except OSError as exc:
            body = f'{{"error":"{exc}"}}\n'.encode()
            self.wfile.write(b"HTTP/1.1 502 Bad Gateway\r\n"
                             + f"Content-Length: {len(body)}\r\n".encode()
                             + b"Connection: close\r\n\r\n" + body)
            return
        self.wfile.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        self._relay(upstream)

    def _plain_http(self, method: str, target: str, headers: dict[str, str]) -> None:
        if "://" in target:
            probe_host = target.split("://", 1)[1].split("/", 1)[0].split(":")[0]
        else:
            probe_host = headers.get("host", "").split(":")[0]
        if probe_host in getattr(self.server, "blocked_hosts", []):
            body = b'{"error":"blocked by policy"}\n'
            self.wfile.write(b"HTTP/1.1 403 Forbidden\r\n"
                             + f"Content-Length: {len(body)}\r\n".encode()
                             + b"Connection: close\r\n\r\n" + body)
            return
        if "://" in target:
            rest = target.split("://", 1)[1]
            hostport, _, path = rest.partition("/")
            path = "/" + path
        else:
            hostport, path = headers.get("host", ""), target
        host, _, port = hostport.partition(":")
        port = int(port or 80)
        address = host
        dns = getattr(self.server, "dns", None)
        if dns and not host.replace(".", "").isdigit():
            dns_host, _, dns_port = dns.partition(":")
            resolved = _dns_lookup(dns_host, int(dns_port or 53), host)
            if resolved:
                address = resolved
        try:
            conn = http.client.HTTPConnection(address, port, timeout=5)
            conn.request(method, path, headers={"Host": hostport})
            resp = conn.getresponse()
            body = resp.read()
            self.wfile.write(f"HTTP/1.1 {resp.status} {resp.reason}\r\n".encode())
            self.wfile.write(f"Content-Length: {len(body)}\r\n\r\n".encode())
            self.wfile.write(body)
            conn.close()
        except OSError as exc:
            body = f"502 bad gateway: {exc}\n".encode()
            self.wfile.write(b"HTTP/1.1 502 Bad Gateway\r\n"
                             + f"Content-Length: {len(body)}\r\n".encode()
                             + b"\r\n" + body)

    def _relay(self, upstream: socket.socket) -> None:
        """双向字节泵：隧道建立后只在两个方向搬运字节，不解析内容。"""
        def pump(src: socket.socket, dst: socket.socket) -> None:
            try:
                while True:
                    data = src.recv(65536)
                    if not data:
                        break
                    dst.sendall(data)
            except OSError:
                pass
            finally:
                try:
                    dst.shutdown(socket.SHUT_WR)
                except OSError:
                    pass

        threads = [threading.Thread(target=pump, args=(self.connection, upstream), daemon=True),
                   threading.Thread(target=pump, args=(upstream, self.connection), daemon=True)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()


# --------------------------------------------------------------------------- 编排
class LabProcess:
    """按 workspace/lab.yaml 拉起全部实验服务，支持热重载。"""

    def __init__(self, workspace: Path):
        self.workspace = workspace
        self.servers: list[EdgeServer] = []
        self.proxies: list[ForwardProxy] = []
        self.firewalls: list[Firewall] = []
        self.clients: list[ClientFetcher] = []
        self.dns: DNSServer | None = None
        self.config: dict = {}
        self.errors: list[str] = []
        self._limiter = RateLimiter()

    def start(self) -> dict:
        self.errors = []
        self.config = load_config(self.workspace)
        self.config["_limiter"] = self._limiter
        edge = self.config.get("edge", {}) or {}

        # 遗留服务：先起，才能制造端口占用
        for svc in self.config.get("extra_services", []) or []:
            if svc.get("listen") and svc.get("root"):
                cfg = {"edge": {"http": {"vhosts": {
                    "_legacy": {"server_names": [], "root": svc["root"]}},
                    "default_vhost": "_legacy"}}}
                self.servers.append(EdgeServer(svc["listen"], self.workspace, cfg,
                                               label=svc.get("name", "legacy")))

        # upstream：带 root 的真实起一个 HTTP 服务
        for name, up in (self.config.get("upstreams") or {}).items():
            if up.get("listen") and up.get("root"):
                up_cfg = {"edge": {"http": {"vhosts": {
                    "_upstream": {"server_names": [], "root": up["root"],
                                  "delay": up.get("delay", 0)}},
                    "default_vhost": "_upstream"}}}
                self.servers.append(EdgeServer(up["listen"], self.workspace, up_cfg,
                                               label=f"upstream-{name}"))

        http = edge.get("http", {}) or {}
        if http.get("listen"):
            self.servers.append(EdgeServer(http["listen"], self.workspace, self.config,
                                           label="edge"))
        https = edge.get("https", {}) or {}
        if https.get("listen"):
            self.servers.append(EdgeServer(https["listen"], self.workspace, self.config,
                                           https=True, label="edge-tls"))
        for s in self.servers:
            s.start()
            if s.error:
                self.errors.append(s.error)

        proxy_cfg = self.config.get("forward_proxy", {}) or {}
        if proxy_cfg.get("listen"):
            proxy = ForwardProxy(proxy_cfg["listen"], proxy_cfg.get("allow_connect", []),
                                 dns=(self.config.get("dns", {}) or {}).get("listen"),
                                 match=proxy_cfg.get("match", "exact"),
                                 blocked_hosts=proxy_cfg.get("blocked_hosts"))
            proxy.start()
            self.proxies.append(proxy)
            if proxy.error:
                self.errors.append(proxy.error)

        for name, pconf in (self.config.get("forward_proxies", {}) or {}).items():
            proxy = ForwardProxy(pconf["listen"], pconf.get("allow_connect", []),
                                 dns=(self.config.get("dns", {}) or {}).get("listen"),
                                 match=pconf.get("match", "exact"),
                                 blocked_hosts=pconf.get("blocked_hosts"))
            proxy.start()
            self.proxies.append(proxy)
            if proxy.error:
                self.errors.append(f"{name}: {proxy.error}")

        fw_cfg = self.config.get("firewall", {}) or {}
        if fw_cfg.get("listen"):
            fw = Firewall(fw_cfg["listen"], fw_cfg["upstream"],
                          fw_cfg.get("blocked", []), match=fw_cfg.get("match", "exact"),
                          mode=fw_cfg.get("mode", "drop"), label=fw_cfg.get("name", "firewall"))
            fw.start()
            if fw.error:
                self.errors.append(fw.error)
            else:
                self.firewalls.append(fw)

        for name, fw_cfg in (self.config.get("firewalls", {}) or {}).items():
            fw = Firewall(fw_cfg["listen"], fw_cfg["upstream"], fw_cfg.get("blocked", []),
                          match=fw_cfg.get("match", "exact"), mode=fw_cfg.get("mode", "drop"),
                          label=name)
            fw.start()
            if fw.error:
                self.errors.append(fw.error)
            else:
                self.firewalls.append(fw)

        client_cfg = self.config.get("client", {}) or {}
        if client_cfg.get("listen"):
            client = ClientFetcher(client_cfg["listen"], self.config)
            client.start()
            if client.error:
                self.errors.append(client.error)
            else:
                self.clients.append(client)

        dns_cfg = self.config.get("dns", {}) or {}
        if dns_cfg.get("listen"):
            self.dns = DNSServer(dns_cfg["listen"], dns_cfg.get("records", {}),
                                 axfr_allowed=bool(dns_cfg.get("axfr_allowed", False)))
            self.dns.start()
            self.dns.wait_ready(3)
        return {"servers": len(self.servers), "errors": list(self.errors)}

    def stop(self) -> None:
        for s in self.servers:
            s.stop()
        self.servers = []
        for p in self.proxies:
            p.stop()
        self.proxies = []
        for fw in self.firewalls:
            fw.stop()
        self.firewalls = []
        for c in self.clients:
            c.stop()
        self.clients = []
        if self.dns:
            self.dns.stop()
            self.dns = None

    def reload(self) -> dict:
        self.stop()
        return self.start()


class ForwardProxy:
    """正向代理：CONNECT 隧道 + 普通 HTTP 转发，按目标主机 ACL 放行。"""

    def __init__(self, listen: str, allowed_connect: list[str], dns: str | None = None,
                 match: str = "exact", blocked_hosts: list[str] | None = None):
        self.host, port = listen.split(":")
        self.port = int(port)
        self.allowed_connect = [h.lower() for h in allowed_connect]
        self.dns = dns
        self.match = match
        self.blocked_hosts = [h.lower() for h in (blocked_hosts or [])]
        self._server: socketserver.ThreadingTCPServer | None = None
        self._thread: threading.Thread | None = None
        self.error: str | None = None

    def start(self) -> None:
        class _Server(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads = True

        _Server.allowed_connect = self.allowed_connect  # type: ignore[attr-defined]
        _Server.dns = self.dns  # type: ignore[attr-defined]
        _Server.match = self.match  # type: ignore[attr-defined]
        _Server.blocked_hosts = self.blocked_hosts  # type: ignore[attr-defined]
        try:
            self._server = _Server((self.host, self.port), _ProxyHandler)
        except OSError as exc:
            self.error = f"forward_proxy 监听 {self.host}:{self.port} 失败：{exc}"
            return
        self._thread = threading.Thread(target=self._server.serve_forever,
                                        daemon=True, name="forward-proxy")
        self._thread.start()

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread:
            self._thread.join(timeout=3)
            self._thread = None


def _dns_lookup(server: str, port: int, name: str, timeout: float = 3.0) -> str | None:
    """通过实验 DNS 做一次真实 A 查询（正向代理解析 CONNECT 目标用）。"""
    qname = b"".join(bytes([len(p)]) + p.encode() for p in name.split(".")) + b"\x00"
    query = struct.pack("!HHHHHH", 0x4321, 0x0100, 1, 0, 0, 0) + qname + struct.pack("!HH", 1, 1)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    try:
        sock.sendto(query, (server, int(port)))
        data, _ = sock.recvfrom(4096)
    except OSError:
        return None
    finally:
        sock.close()

    def skip_name(buf: bytes, off: int) -> int:
        while True:
            length = buf[off]
            if length == 0:
                return off + 1
            if length & 0xC0:
                return off + 2
            off += 1 + length

    _qid, _flags, _qd, ancount, _ns, _ar = struct.unpack("!HHHHHH", data[:12])
    off = skip_name(data, 12) + 4
    for _ in range(ancount):
        off = skip_name(data, off)
        rtype, _rclass, _ttl, rdlen = struct.unpack("!HHIH", data[off : off + 10])
        off += 10
        if rtype == 1 and rdlen == 4:
            return socket.inet_ntoa(data[off : off + 4])
        off += rdlen
    return None


# ------------------------------------------------------------------- 中间盒/防火墙
def _peek_target(sock: socket.socket) -> tuple[bytes, str]:
    """读取首个数据包，尽量解析出 HTTP Host 或 TLS SNI。返回 (原始数据, 目标)。"""
    try:
        sock.settimeout(2.0)
        data = sock.recv(4096)
    except OSError:
        return b"", ""
    if not data:
        return b"", ""
    if data[0] == 0x16:  # TLS handshake：解析 ClientHello 的 SNI
        try:
            pos = 43  # record(5) + handshake header(4) + version(2) + random(32)
            if pos + 2 > len(data):
                return data, ""
            session_len = data[pos]
            pos += 1 + session_len
            cipher_len = struct.unpack("!H", data[pos:pos + 2])[0]
            pos += 2 + cipher_len
            comp_len = data[pos]
            pos += 1 + comp_len
            pos += 2  # extensions length
            end = len(data)
            while pos + 4 <= end:
                ext_type, ext_len = struct.unpack("!HH", data[pos:pos + 4])
                pos += 4
                if ext_type == 0:  # server_name
                    name_len = struct.unpack("!H", data[pos + 3:pos + 5])[0]
                    return data[pos + 5:pos + 5 + name_len].decode(errors="replace").lower()
                pos += ext_len
        except (struct.error, IndexError):
            return data, ""
        return data, ""
    text = data.decode("iso-8859-1", errors="replace")
    for line in text.split("\r\n"):
        if line.lower().startswith("host:"):
            return data, line.split(":", 1)[1].strip().split(":")[0].lower()
    return data, ""


class Firewall:
    """模拟中间盒：按目标（Host/SNI）丢弃连接，而不是按端口。

    这正是"同端口不同目标生死相反"的最小复现。
    """

    def __init__(self, listen: str, upstream: str, blocked: list[str],
                 match: str = "exact", mode: str = "drop", label: str = "firewall"):
        self.host, port = listen.split(":")
        self.port = int(port)
        self.upstream_host, upstream_port = upstream.split(":")
        self.upstream_port = int(upstream_port)
        self.blocked = [b.lower() for b in blocked]
        self.match = match
        self.mode = mode
        self.label = label
        self._server: socketserver.ThreadingTCPServer | None = None
        self._thread: threading.Thread | None = None
        self.error: str | None = None

    def _blocked(self, target: str) -> bool:
        if not target:
            return False
        if self.match == "suffix":
            return any(target == b or target.endswith(b) for b in self.blocked)
        return target in self.blocked

    def start(self) -> None:
        firewall = self

        class _Handler(socketserver.BaseRequestHandler):
            def handle(self) -> None:
                sock: socket.socket = self.request
                first, target = _peek_target(sock)
                if firewall._blocked(target):
                    if firewall.mode == "reset":
                        time.sleep(0.05)
                    try:
                        sock.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    sock.close()
                    return
                try:
                    upstream = socket.create_connection(
                        (firewall.upstream_host, firewall.upstream_port), timeout=5)
                except OSError:
                    sock.close()
                    return
                if first:
                    upstream.sendall(first)
                _pump(sock, upstream)

        class _Server(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads = True

        try:
            self._server = _Server((self.host, self.port), _Handler)
        except OSError as exc:
            self.error = f"{self.label} 监听 {self.host}:{self.port} 失败：{exc}"
            return
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True,
                                        name=f"firewall-{self.port}")
        self._thread.start()

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread:
            self._thread.join(timeout=3)
            self._thread = None


def _pump(client: socket.socket, upstream: socket.socket) -> None:
    def pipe(src: socket.socket, dst: socket.socket) -> None:
        try:
            while True:
                data = src.recv(65536)
                if not data:
                    break
                dst.sendall(data)
        except OSError:
            pass
        finally:
            try:
                dst.shutdown(socket.SHUT_WR)
            except OSError:
                pass

    threads = [threading.Thread(target=pipe, args=(client, upstream), daemon=True),
               threading.Thread(target=pipe, args=(upstream, client), daemon=True)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


# ------------------------------------------------------------------- 客户端出口
class ClientFetcher:
    """模拟客户端：按配置的出口（campus/cellular 代理）抓取媒体，暴露 /fetch。"""

    def __init__(self, listen: str, config: dict):
        self.host, port = listen.split(":")
        self.port = int(port)
        self.config = config
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.error: str | None = None

    def _fetch(self) -> tuple[int, bytes]:
        cfg = self.config.get("client", {}) or {}
        egress = cfg.get("egress", "campus")
        proxies = cfg.get("proxies", {}) or {}
        proxy = proxies.get(egress)
        url = cfg.get("target", "")
        if not proxy or not url:
            return 500, b'{"error":"client config incomplete"}\n'
        host, _, port = proxy.partition(":")
        try:
            conn = http.client.HTTPConnection(host, int(port or 80), timeout=6)
            conn.request("GET", url, headers={"Host": url.split("//", 1)[-1].split("/", 1)[0]})
            resp = conn.getresponse()
            body = resp.read()
            conn.close()
            return resp.status, body
        except OSError as exc:
            return 502, f'{{"error":"{exc}"}}\n'.encode()

    def start(self) -> None:
        fetcher = self

        class _Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, fmt: str, *args: Any) -> None:
                pass

            def do_GET(self) -> None:
                if self.path.split("?", 1)[0] != "/fetch":
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status, body = fetcher._fetch()
                self.send_response(status)
                self.send_header("Content-Type", "application/json" if status != 200 else "text/plain")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        class _Server(ThreadingHTTPServer):
            allow_reuse_address = True
            daemon_threads = True

        try:
            self._server = _Server((self.host, self.port), _Handler)
        except OSError as exc:
            self.error = f"client 监听 {self.host}:{self.port} 失败：{exc}"
            return
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True,
                                        name=f"client-{self.port}")
        self._thread.start()

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread:
            self._thread.join(timeout=3)
            self._thread = None
