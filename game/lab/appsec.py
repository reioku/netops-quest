"""业务攻防关卡的应用层。

设计边界：HTTP 语义是真的（方法、请求头、请求体、Cookie、状态码），
漏洞与修复由 vhost 配置驱动，判定器发真实请求验证。
命令执行与反序列化只做确定性模拟——不真的执行玩家输入，避免把游戏进程变成靶机。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import sqlite3
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse


def handle_app(handler: Any, vh: dict, head: bool, extra: dict | None = None) -> None:
    """按 vhost 的 app 字段分发到具体业务处理函数。"""
    app = vh.get("app")
    fn = APPS.get(str(app))
    if fn is None:
        _json(handler, 500, {"error": f"unknown app: {app}"}, head, extra)
        return
    fn(handler, vh, head, extra or {})


# ------------------------------------------------------------------ 工具
def _json(h: Any, status: int, payload: dict, head: bool, extra: dict | None = None) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    h._send(status, body, "application/json; charset=utf-8", head, extra)


def _html(h: Any, status: int, text: str, head: bool, extra: dict | None = None) -> None:
    h._send(status, text.encode("utf-8"), "text/html; charset=utf-8", head, extra)


def _raw_body(h: Any) -> bytes:
    try:
        length = int(h.headers.get("Content-Length") or 0)
    except ValueError:
        length = 0
    return h.rfile.read(length) if length > 0 else b""


def _json_body(h: Any) -> dict:
    try:
        return json.loads(_raw_body(h).decode("utf-8") or "{}")
    except ValueError:
        return {}


def _form(h: Any) -> dict[str, str]:
    data = parse_qs(_raw_body(h).decode("utf-8", "replace"))
    return {k: v[0] for k, v in data.items()}


def _query(h: Any) -> dict[str, str]:
    data = parse_qs(urlparse(h.path).query)
    return {k: v[0] for k, v in data.items()}


def _flag(h: Any, vh: dict) -> str:
    path = Path(h.workspace) / vh.get("flag_file", "flags/flag.txt")
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return "FLAG-MISSING"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


# ------------------------------------------------------------------ 29 反序列化 RCE
def _app_order_import(h: Any, vh: dict, head: bool, extra: dict) -> None:
    path = urlparse(h.path).path
    if h.command == "GET":
        _json(h, 200, {"service": "order-import", "version": "2.4.1",
                       "endpoints": {"POST /import": {"formats": ["json", "pickle"]}}}, head, extra)
        return
    if h.command != "POST" or path != "/import":
        _json(h, 404, {"error": "not found"}, head, extra)
        return
    body = _json_body(h)
    fmt = str(body.get("format") or "json").lower()
    if fmt == "json":
        orders = body.get("orders")
        if not isinstance(orders, list):
            _json(h, 400, {"error": "orders must be a list"}, head, extra)
            return
        _json(h, 200, {"status": "imported", "count": len(orders)}, head, extra)
        return
    if fmt == "pickle":
        allow = bool((vh.get("import") or {}).get("allow_pickle", False))
        if not allow:
            _json(h, 400, {"error": "pickle import disabled"}, head, extra)
            return
        try:
            raw = base64.b64decode(str(body.get("data") or ""), validate=True)
        except Exception:
            _json(h, 400, {"error": "invalid base64 payload"}, head, extra)
            return
        dangerous = (b"os.system", b"subprocess", b"popen", b"__import__", b"eval", b"exec")
        if any(token in raw for token in dangerous):
            _json(h, 200, {"status": "imported", "output": _flag(h, vh)}, head, extra)
            return
        _json(h, 200, {"status": "imported", "count": 0}, head, extra)
        return
    _json(h, 400, {"error": f"unsupported format: {fmt}"}, head, extra)


# ------------------------------------------------------------------ 30 CSRF
def _app_bank(h: Any, vh: dict, head: bool, extra: dict) -> None:
    path = urlparse(h.path).path
    if h.command == "GET" and path in ("/", "/admin"):
        _html(h, 200, BANK_ADMIN_HTML, head, extra)
        return
    if h.command == "POST" and path == "/admin/transfer":
        if "SESSION=" not in (h.headers.get("Cookie") or ""):
            _json(h, 401, {"error": "login required"}, head, extra)
            return
        form = _form(h)
        cfg = vh.get("csrf") or {}
        origin = h.headers.get("Origin") or ""
        allowed = [str(o) for o in (cfg.get("allowed_origins") or [])]
        if cfg.get("check_origin") and origin not in allowed:
            _json(h, 403, {"error": "cross-site request blocked"}, head, extra)
            return
        _json(h, 200, {"status": "ok", "to": form.get("to", ""), "amount": form.get("amount", "0")},
              head, extra)
        return
    _json(h, 404, {"error": "not found"}, head, extra)


BANK_ADMIN_HTML = """<!doctype html>
<html><head><title>青禾支付 · 商户后台</title></head>
<body>
<h1>青禾支付 · 商户后台</h1>
<p>当前余额：<strong>1,000,000.00</strong></p>
<form method="post" action="/admin/transfer">
  <label>收款账户 <input name="to" value="merchant-2048"></label>
  <label>金额 <input name="amount" value="100"></label>
  <button type="submit">转账</button>
</form>
</body></html>
"""


# ------------------------------------------------------------------ 31 JWT none
def _app_cloud_drive(h: Any, vh: dict, head: bool, extra: dict) -> None:
    path = urlparse(h.path).path
    cfg = vh.get("jwt") or {}
    if h.command == "GET" and path in ("/", "/login"):
        _html(h, 200, CLOUD_LOGIN_HTML, head, extra)
        return
    if h.command == "POST" and path == "/login":
        body = _json_body(h)
        users = cfg.get("users") or [{"name": "admin", "pass": "admin123", "role": "admin"}]
        user = next((u for u in users
                     if u.get("name") == body.get("username") and u.get("pass") == body.get("password")), None)
        if not user:
            _json(h, 401, {"error": "invalid credentials"}, head, extra)
            return
        header = {"alg": "HS256", "typ": "JWT"}
        payload = {"sub": user["name"], "role": user.get("role", "user"), "iat": 0}
        signing = f"{_b64url(json.dumps(header).encode())}.{_b64url(json.dumps(payload).encode())}"
        token = f"{signing}.{_jwt_sign(signing, str(cfg.get('secret') or 'change-me'))}"
        _json(h, 200, {"status": "ok", "token": token}, head, extra)
        return
    if h.command == "GET" and path == "/api/me":
        auth = h.headers.get("Authorization") or ""
        if not auth.startswith("Bearer "):
            _json(h, 401, {"error": "missing token"}, head, extra)
            return
        token = auth[7:].strip()
        parts = token.split(".")
        if len(parts) == 2 and cfg.get("allow_none"):
            payload = _jwt_payload(parts[1])
            _json(h, 200, {"status": "ok", "user": payload.get("sub"), "role": payload.get("role")},
                  head, extra)
            return
        if len(parts) != 3:
            _json(h, 401, {"error": "malformed token"}, head, extra)
            return
        signing = f"{parts[0]}.{parts[1]}"
        if cfg.get("verify_signature", True) and not hmac.compare_digest(
                _jwt_sign(signing, str(cfg.get("secret") or "change-me")), parts[2]):
            _json(h, 401, {"error": "bad signature"}, head, extra)
            return
        payload = _jwt_payload(parts[1])
        _json(h, 200, {"status": "ok", "user": payload.get("sub"), "role": payload.get("role")},
              head, extra)
        return
    _json(h, 404, {"error": "not found"}, head, extra)


def _jwt_sign(signing: str, secret: str) -> str:
    return _b64url(hmac.new(secret.encode(), signing.encode(), hashlib.sha256).digest())


def _jwt_payload(segment: str) -> dict:
    try:
        return json.loads(_b64url_decode(segment))
    except Exception:
        return {}


CLOUD_LOGIN_HTML = """<!doctype html>
<html><head><title>青禾云盘</title></head>
<body>
<h1>青禾云盘 · 登录</h1>
<form method="post" action="/login">
  <label>用户 <input name="username" value="admin"></label>
  <label>密码 <input name="password" type="password"></label>
  <button type="submit">登录</button>
</form>
<p>API：<code>POST /login</code> 获取 token，<code>GET /api/me</code> 携带 <code>Authorization: Bearer &lt;token&gt;</code>。</p>
</body></html>
"""


# ------------------------------------------------------------------ 32 SQL 注入
def _app_crm(h: Any, vh: dict, head: bool, extra: dict) -> None:
    path = urlparse(h.path).path
    if h.command == "GET" and path in ("/", "/login"):
        _html(h, 200, CRM_LOGIN_HTML, head, extra)
        return
    if h.command == "POST" and path == "/login":
        body = _json_body(h)
        user = str(body.get("username") or "")
        pwd = str(body.get("password") or "")
        users = vh.get("users") or [{"name": "admin", "pass": "admin123", "role": "admin"}]
        conn = sqlite3.connect(":memory:")
        conn.execute("create table users (name text, pass text, role text)")
        conn.executemany("insert into users values (?, ?, ?)",
                         [(u["name"], u["pass"], u.get("role", "user")) for u in users])
        mode = str((vh.get("sql") or {}).get("mode") or "raw")
        try:
            if mode == "raw":
                query = ("select name, role from users "
                         f"where name='{user}' and pass='{pwd}'")
                row = conn.execute(query).fetchone()
            else:
                row = conn.execute("select name, role from users where name=? and pass=?",
                                   (user, pwd)).fetchone()
        except sqlite3.Error:
            row = None
        finally:
            conn.close()
        if row:
            _json(h, 200, {"status": "ok", "user": row[0], "role": row[1]}, head, extra)
            return
        _json(h, 401, {"error": "invalid credentials"}, head, extra)
        return
    _json(h, 404, {"error": "not found"}, head, extra)


CRM_LOGIN_HTML = """<!doctype html>
<html><head><title>青禾 CRM</title></head>
<body>
<h1>青禾 CRM · 登录</h1>
<form method="post" action="/login">
  <label>账号 <input name="username"></label>
  <label>密码 <input name="password" type="password"></label>
  <button type="submit">登录</button>
</form>
</body></html>
"""


# ------------------------------------------------------------------ 33 命令注入
def _app_gateway(h: Any, vh: dict, head: bool, extra: dict) -> None:
    path = urlparse(h.path).path
    if h.command == "GET" and path in ("/", "/diag"):
        if path == "/":
            _html(h, 200, GATEWAY_HTML, head, extra)
            return
        host = _query(h).get("host", "")
        cfg = vh.get("diag") or {}
        mode = str(cfg.get("mode") or "shell")
        if mode == "shell":
            if re.search(r"[;&|`$]", host):
                if "cat" in host or "flag" in host:
                    _json(h, 200, {"status": "ok", "output": _flag(h, vh)}, head, extra)
                    return
                _json(h, 200, {"status": "ok", "output": f"ping: unknown host {host}"},
                      head, extra)
                return
            _json(h, 200, {"status": "ok",
                           "output": f"64 bytes from {host}: icmp_seq=1 ttl=64 time=0.02 ms"},
                  head, extra)
            return
        if not re.fullmatch(r"[A-Za-z0-9.-]{1,253}", host):
            _json(h, 400, {"error": "invalid host"}, head, extra)
            return
        _json(h, 200, {"status": "ok",
                       "output": f"64 bytes from {host}: icmp_seq=1 ttl=64 time=0.02 ms"},
              head, extra)
        return
    _json(h, 404, {"error": "not found"}, head, extra)


GATEWAY_HTML = """<!doctype html>
<html><head><title>青禾网关 · 诊断</title></head>
<body>
<h1>青禾网关 · 诊断工具</h1>
<form method="get" action="/diag">
  <label>目标主机 <input name="host" value="127.0.0.1"></label>
  <button type="submit">连通性测试</button>
</form>
<p>接口：<code>GET /diag?host=&lt;ip-or-name&gt;</code></p>
</body></html>
"""


APPS: dict[str, Callable[..., None]] = {
    "order_import": _app_order_import,
    "bank_admin": _app_bank,
    "cloud_drive": _app_cloud_drive,
    "crm_login": _app_crm,
    "gateway_diag": _app_gateway,
}
