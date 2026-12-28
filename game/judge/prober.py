"""判定器探针：对实验环境发真实 TCP / TLS / HTTP / DNS 请求。

探针只看网络事实（状态码、响应体、证书字段、DNS 应答、能否连上），
完全不接触玩家的任何输入文本。
"""
from __future__ import annotations

import json
import socket
import sys
import ssl
import struct
from pathlib import Path
from typing import Any

from cryptography import x509
from cryptography.x509.oid import NameOID

DEFAULT_TIMEOUT = 3.0


# --------------------------------------------------------------------- 基础工具
def _connect(ip: str, port: int, timeout: float) -> socket.socket:
    sock = socket.create_connection((ip, port), timeout=timeout)
    sock.settimeout(timeout)
    return sock


def _read_response(sock: socket.socket, host: str, path: str, method: str = "GET",
                   extra_headers: dict | None = None, body: str | None = None) -> dict:
    import http.client

    extra = "".join(f"{k}: {v}\r\n" for k, v in (extra_headers or {}).items())
    payload = ""
    if body is not None:
        payload = body
        extra += f"Content-Type: application/json\r\nContent-Length: {len(payload.encode())}\r\n"
    request = (
        f"{method} {path} HTTP/1.1\r\n"
        f"Host: {host}\r\n"
        "User-Agent: netops-quest-judge/1.0\r\n"
        "Accept: */*\r\n"
        f"{extra}"
        "Connection: close\r\n\r\n"
        f"{payload}"
    )
    sock.sendall(request.encode())
    resp = http.client.HTTPResponse(sock, method=method)
    resp.begin()
    body = resp.read()
    return {
        "status": resp.status,
        "reason": resp.reason,
        "headers": {k.lower(): v for k, v in resp.getheaders()},
        "body": body.decode("utf-8", errors="replace"),
        "request": f"{method} {path} HTTP/1.1\nHost: {host}",
        "status_line": f"HTTP/1.1 {resp.status} {resp.reason}",
    }


def _cert_info(der: bytes) -> dict:
    cert = x509.load_der_x509_certificate(der)
    cn = ""
    for attr in cert.subject:
        if attr.oid == NameOID.COMMON_NAME:
            cn = attr.value
    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        sans = san.get_values_for_type(x509.DNSName)
    except x509.ExtensionNotFound:
        sans = []
    issuer = ", ".join(a.value for a in cert.issuer)
    return {
        "subject_cn": cn,
        "san": sans,
        "issuer": issuer,
        "not_after": cert.not_valid_after_utc.strftime("%Y-%m-%d"),
    }


def _tls_probe(ip: str, port: int, sni: str | None, ca: Path | None,
               host: str, path: str, timeout: float) -> dict:
    """真实 TLS 握手：先按 CA 校验，失败则用不校验模式补抓证书证据。"""
    result: dict[str, Any] = {"tls_verify": False, "tls_error": None, "cert": None}
    sock = None
    try:
        ctx = ssl.create_default_context(cafile=str(ca) if ca else None)
        sock = _connect(ip, port, timeout)
        tls = ctx.wrap_socket(sock, server_hostname=sni or host)
        der = tls.getpeercert(binary_form=True)
        result["tls_verify"] = True
        if der:
            result["cert"] = _cert_info(der)
        http = _read_response(tls, host, path)
        result.update(http)
        tls.close()
        return result
    except (ssl.SSLError, ssl.SSLCertVerificationError, OSError) as exc:
        result["tls_error"] = str(exc)
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
    # 第二次：不校验，只为拿到证书内容用于归因
    try:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        sock = _connect(ip, port, timeout)
        tls = ctx.wrap_socket(sock, server_hostname=sni or host)
        der = tls.getpeercert(binary_form=True)
        if der:
            result["cert"] = _cert_info(der)
        http = _read_response(tls, host, path)
        result.update(http)
        tls.close()
    except (ssl.SSLError, OSError) as exc:
        result.setdefault("tls_error", str(exc))
        if "status" not in result:
            result["connect_error"] = str(exc)
    return result


# --------------------------------------------------------------------------- DNS
def _dns_query(server: str, port: int, name: str, timeout: float,
               qtype: int = 1) -> dict:
    """返回 {"a": [(ip, ttl), ...], "cname": [...], "ns": [...]}。"""
    qname = b"".join(bytes([len(p)]) + p.encode() for p in name.split(".")) + b"\x00"
    query = struct.pack("!HHHHHH", 0x1234, 0x0100, 1, 0, 0, 0) + qname + struct.pack("!HH", qtype, 1)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    try:
        sock.sendto(query, (server, port))
        data, _ = sock.recvfrom(4096)
    finally:
        sock.close()

    def skip_name(buf: bytes, off: int) -> int:
        while True:
            if off >= len(buf):
                raise ValueError("DNS 报文截断")
            length = buf[off]
            if length == 0:
                return off + 1
            if length & 0xC0:
                if off + 2 > len(buf):
                    raise ValueError("DNS 报文截断")
                return off + 2
            off += 1 + length
            if off > len(buf):
                raise ValueError("DNS 报文截断")

    def read_name(buf: bytes, pos: int) -> tuple[str, int]:
        labels: list[str] = []
        jumps = 0
        while True:
            if pos >= len(buf):
                raise ValueError("DNS 报文截断")
            length = buf[pos]
            if length == 0:
                pos += 1
                break
            if length & 0xC0:
                if jumps or pos + 2 > len(buf):
                    break
                pointer = struct.unpack("!H", buf[pos : pos + 2])[0] & 0x3FFF
                labels.append(read_name(buf, pointer)[0])
                pos += 2
                jumps += 1
                break
            if pos + 1 + length > len(buf):
                raise ValueError("DNS 报文截断")
            labels.append(buf[pos + 1 : pos + 1 + length].decode(errors="replace"))
            pos += 1 + length
        return ".".join(labels), pos

    result: dict[str, list] = {"a": [], "cname": [], "ns": []}
    try:
        _qid, _flags, _qd, ancount, _ns, _ar = struct.unpack("!HHHHHH", data[:12])
        off = skip_name(data, 12) + 4
        for _ in range(ancount):
            off = skip_name(data, off)
            rtype, _rclass, ttl, rdlen = struct.unpack("!HHIH", data[off : off + 10])
            off += 10
            if off + rdlen > len(data):
                raise ValueError("DNS 报文截断")
            if rtype == 1 and rdlen == 4:
                result["a"].append((socket.inet_ntoa(data[off : off + 4]), ttl))
            elif rtype == 5:
                result["cname"].append(read_name(data, off)[0])
            elif rtype == 2:
                result["ns"].append(read_name(data, off)[0])
            off += rdlen
    except (IndexError, struct.error, ValueError, OSError):
        return {"a": [], "cname": [], "ns": []}
    return result


def _dns_axfr(server: str, port: int, zone: str, timeout: float = 5.0) -> dict:
    """通过 TCP 发 AXFR 请求，返回 {"rcode": int, "answers": int}。"""
    qname = b"".join(bytes([len(p)]) + p.encode() for p in zone.split(".")) + b"\x00"
    query = struct.pack("!HHHHHH", 0x4321, 0x0000, 1, 0, 0, 0) + qname + struct.pack("!HH", 252, 1)
    out = {"rcode": None, "answers": 0}
    try:
        sock = socket.create_connection((server, port), timeout=timeout)
        sock.sendall(struct.pack("!H", len(query)) + query)
        header = sock.recv(2)
        if len(header) < 2:
            return out
        length = struct.unpack("!H", header)[0]
        data = b""
        while len(data) < length:
            chunk = sock.recv(length - len(data))
            if not chunk:
                break
            data += chunk
        sock.close()
    except OSError:
        return out
    if len(data) < 12:
        return out
    _qid, flags, _qd, ancount, _ns, _ar = struct.unpack("!HHHHHH", data[:12])
    out["rcode"] = flags & 0x000F
    out["answers"] = ancount
    return out


def _connect_probe(proxy_ip: str, proxy_port: int, target: str, host: str,
                   path: str, timeout: float) -> dict:
    """真实 CONNECT 隧道：连代理 → CONNECT → 在隧道里发 HTTP 请求。"""
    out: dict[str, Any] = {"proxy": f"{proxy_ip}:{proxy_port}", "target": target}
    try:
        sock = _connect(proxy_ip, proxy_port, timeout)
    except OSError as exc:
        out["connect_error"] = str(exc)
        return out
    try:
        sock.sendall(f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n\r\n".encode())
        status_line = sock.makefile("rb").readline().decode(errors="replace").strip()
        out["proxy_status_line"] = status_line
        if " 200" not in status_line:
            out["proxy_status"] = int(status_line.split(" ")[1]) if len(status_line.split()) > 1 else None
            return out
        out["proxy_status"] = 200
        http = _read_response(sock, host, path)
        out.update(http)
        sock.close()
        return out
    except OSError as exc:
        out["connect_error"] = str(exc)
        return out


# ------------------------------------------------------------------------- 探针
def _check(checks: list[dict], name: str, expected: Any, actual: Any, ok: bool) -> None:
    checks.append({"check": name, "expected": expected, "actual": actual, "pass": bool(ok)})


def run_probe(spec: dict, workspace: Path) -> dict:
    """执行一条探针，返回结构化结果。判据全部来自真实网络响应。"""
    kind = spec["kind"]
    timeout = float(spec.get("timeout", DEFAULT_TIMEOUT))
    port = int(spec.get("port", 0) or 0)
    connect_ip = spec.get("connect_ip", "127.0.0.1")
    host = spec.get("host", "")
    path = spec.get("path", "/")
    checks: list[dict] = []
    evidence: dict[str, Any] = {"kind": kind, "connect": f"{connect_ip}:{port}"}
    ok = True
    reason = ""

    if kind == "tcp":
        err = None
        try:
            sock = _connect(connect_ip, port, timeout)
            sock.close()
        except OSError as exc:
            err = str(exc)
        connected = err is None
        evidence["connected"] = connected
        evidence["error"] = err
        expect_fail = spec.get("expect_connect_fail", False)
        _check(checks, "connect", "fail" if expect_fail else "success",
               "connected" if connected else f"failed ({err})", connected != expect_fail)

    elif kind == "dns":
        parsed = {"a": [], "cname": [], "ns": []}
        try:
            parsed = _dns_query(connect_ip, port, host, timeout,
                                qtype=int(spec.get("qtype", 1)))
            answers = [ip for ip, _ttl in parsed["a"]]
            ttls = [ttl for _ip, ttl in parsed["a"]]
            cnames = parsed["cname"]
            error = None
        except OSError as exc:
            answers, ttls, cnames, error = [], [], [], str(exc)
        evidence["dns_answers"] = answers
        evidence["dns_ttls"] = ttls
        if cnames:
            evidence["dns_cnames"] = cnames
        evidence["error"] = error
        expected = spec.get("expect_answers")
        if expected is not None:
            _check(checks, "dns_answers", expected, answers,
                   set(answers) == set(expected))
        if "expect_answer_count" in spec:
            _check(checks, "dns_answer_count", spec["expect_answer_count"],
                   len(answers), len(answers) == spec["expect_answer_count"])
        if "expect_cname" in spec:
            _check(checks, "dns_cname", spec["expect_cname"], cnames,
                   set(cnames) == set(spec["expect_cname"]))
        if "expect_ns_names" in spec:
            ns_names = parsed.get("ns") or []
            evidence["dns_ns"] = ns_names
            _check(checks, "dns_ns_names", spec["expect_ns_names"], ns_names,
                   set(ns_names) == set(spec["expect_ns_names"]))
        if "expect_axfr" in spec:
            ax = _dns_axfr(connect_ip, port, host, timeout)
            evidence["axfr"] = ax
            expected = spec["expect_axfr"]
            if expected == "refused":
                _check(checks, "dns_axfr", "REFUSED (rcode=5)", ax["rcode"],
                       ax["rcode"] == 5)
            else:
                _check(checks, "dns_axfr", "allowed", ax["answers"], ax["answers"] > 0)
        if "expect_ttl_max" in spec:
            worst = max(ttls) if ttls else None
            _check(checks, "dns_ttl_max", spec["expect_ttl_max"], worst,
                   worst is not None and worst <= spec["expect_ttl_max"])

    elif kind == "connect":
        target = spec["target"]
        resp = _connect_probe(connect_ip, port, target, host, path, timeout)
        evidence.update({k: resp.get(k) for k in ("proxy", "target", "proxy_status_line",
                                                  "request", "status_line", "headers")})
        evidence["body_excerpt"] = (resp.get("body") or "")[:200]
        if resp.get("connect_error"):
            evidence["error"] = resp["connect_error"]
        expected_proxy = spec.get("expect_proxy_status", 200)
        _check(checks, "proxy_connect", expected_proxy, resp.get("proxy_status"),
               resp.get("proxy_status") == expected_proxy)
        if resp.get("proxy_status") != 200:
            return _finish(spec, checks, evidence, connect_ip, port, host)
        if "expect_status" in spec:
            _check(checks, "status", spec["expect_status"], resp.get("status"),
                   resp.get("status") == spec["expect_status"])
        if "expect_body" in spec:
            _check(checks, "body_contains", spec["expect_body"],
                   evidence["body_excerpt"], spec["expect_body"] in (resp.get("body") or ""))

    elif kind == "http":
        repeat = int(spec.get("repeat", 1))
        responses = []
        extra_headers = spec.get("headers") or {}
        method = spec.get("method", "GET")
        body = spec.get("body")
        for _ in range(repeat):
            try:
                sock = _connect(connect_ip, port, timeout)
                resp = _read_response(sock, host, path, method=method,
                                      extra_headers=extra_headers, body=body)
                sock.close()
            except OSError as exc:
                resp = {"status": None, "body": "", "headers": {}, "status_line": "",
                        "request": f"GET {path} HTTP/1.1\nHost: {host}", "error": str(exc)}
            responses.append(resp)
        resp = responses[0]
        evidence.update({k: resp.get(k) for k in ("request", "status_line", "headers")})
        evidence["body_excerpt"] = (resp.get("body") or "")[:200]
        evidence["statuses"] = [r.get("status") for r in responses]
        if repeat > 1:
            evidence["note"] = f"连续 {repeat} 次请求，用于验证限流/突发行为"
        if "error" in resp:
            evidence["error"] = resp["error"]
        if "expect_status" in spec:
            statuses = [r.get("status") for r in responses]
            _check(checks, "status", spec["expect_status"], statuses,
                   all(s == spec["expect_status"] for s in statuses))
        if "expect_body" in spec:
            _check(checks, "body_contains", spec["expect_body"],
                   evidence["body_excerpt"], spec["expect_body"] in (resp.get("body") or ""))
        if "expect_json" in spec:
            parsed_body = None
            try:
                parsed_body = json.loads(resp.get("body") or "")
            except ValueError:
                parsed_body = None
            evidence["json"] = parsed_body
            expected = spec["expect_json"]
            ok = parsed_body is not None and all(parsed_body.get(k) == v
                                                 for k, v in expected.items())
            _check(checks, "json_fields", expected, parsed_body, ok)
        if spec.get("expect_no_response"):
            _check(checks, "no_response", True, resp.get("status"),
                   resp.get("status") is None)
        if "expect_body_not_contains" in spec:
            body = resp.get("body") or ""
            hits = [needle for needle in spec["expect_body_not_contains"] if needle in body]
            _check(checks, "body_not_contains", spec["expect_body_not_contains"],
                   hits or "none", not hits)
        if "expect_header_contains" in spec:
            lower = {k.lower(): v for k, v in (resp.get("headers") or {}).items()}
            for header, needles in spec["expect_header_contains"].items():
                actual = lower.get(header.lower()) or ""
                missing = [n for n in needles if n.lower() not in actual.lower()]
                _check(checks, f"header_contains:{header}", needles,
                       actual or None, not missing)
        if "expect_header_not" in spec:
            lower = {k.lower(): v for k, v in (resp.get("headers") or {}).items()}
            for header, forbidden in spec["expect_header_not"].items():
                actual = lower.get(header.lower())
                _check(checks, f"header_not:{header}", forbidden, actual,
                       actual not in forbidden)

    elif kind == "script":
        # 关卡自带的脚本（不是玩家输入）：跑完后校验客观输出
        import subprocess
        stdout = ""
        for cmd in spec.get("run", []):
            if cmd and cmd[0] == "python":
                cmd = [sys.executable, *cmd[1:]]
            try:
                proc = subprocess.run(cmd, cwd=str(workspace), capture_output=True,
                                      text=True, encoding="utf-8", errors="replace", timeout=30)
                stdout = (proc.stdout or "") + (proc.stderr or "")
                if proc.returncode != 0:
                    evidence["script_error"] = stdout[-300:]
                    break
            except (OSError, subprocess.TimeoutExpired) as exc:
                evidence["script_error"] = str(exc)
                break
        evidence["stdout"] = stdout[-500:]
        parsed = None
        for line in reversed(stdout.strip().splitlines()):
            line = line.strip()
            if line.startswith("{"):
                try:
                    parsed = json.loads(line)
                    break
                except ValueError:
                    continue
        evidence["json"] = parsed
        if "expect_json" in spec:
            expected = spec["expect_json"]
            ok = parsed is not None and all(parsed.get(k) == v for k, v in expected.items())
            _check(checks, "json_fields", expected, parsed, ok)

    elif kind == "https":
        ca = None
        if spec.get("ca"):
            ca = workspace / spec["ca"]
        resp = _tls_probe(connect_ip, port, spec.get("sni"), ca, host, path, timeout)
        evidence.update({k: resp.get(k) for k in ("request", "status_line", "headers", "cert")})
        evidence["tls_verify"] = resp.get("tls_verify")
        evidence["tls_error"] = resp.get("tls_error")
        evidence["body_excerpt"] = (resp.get("body") or "")[:200]
        if "connect_error" in resp:
            evidence["error"] = resp["connect_error"]
        if "expect_tls_verify" in spec:
            _check(checks, "tls_verify", spec["expect_tls_verify"], resp.get("tls_verify"),
                   resp.get("tls_verify") == spec["expect_tls_verify"])
        cert = resp.get("cert") or {}
        if "expect_cert_cn" in spec:
            _check(checks, "cert_cn", spec["expect_cert_cn"], cert.get("subject_cn"),
                   cert.get("subject_cn") == spec["expect_cert_cn"])
        if "expect_cert_san" in spec:
            _check(checks, "cert_san_contains", spec["expect_cert_san"], cert.get("san"),
                   spec["expect_cert_san"] in (cert.get("san") or []))
        if "expect_status" in spec:
            _check(checks, "status", spec["expect_status"], resp.get("status"),
                   resp.get("status") == spec["expect_status"])
        if "expect_body" in spec:
            _check(checks, "body_contains", spec["expect_body"],
                   evidence["body_excerpt"], spec["expect_body"] in (resp.get("body") or ""))
    else:
        raise ValueError(f"未知探针类型: {kind}")

    return _finish(spec, checks, evidence, connect_ip, port, host)


def _finish(spec: dict, checks: list[dict], evidence: dict, connect_ip: str,
            port: int, host: str) -> dict:
    failed = [c for c in checks if not c["pass"]]
    ok = not failed
    if failed:
        f = failed[0]
        if f["check"] == "connect":
            reason = (f"连接 {connect_ip}:{port} " +
                      ("成功了，但这一关期望它不可达（说明黑洞 IP 被错误地接上了服务）"
                       if spec.get("expect_connect_fail") else f"失败：{f['actual']}"))
        elif f["check"] == "status":
            if isinstance(f["actual"], list) and len(f["actual"]) > 1:
                reason = (f"连续 {len(f['actual'])} 次请求的状态码是 {f['actual']}，"
                          f"期望全部为 {f['expected']}；说明存在限流/突发被拒")
            else:
                actual = f["actual"][0] if isinstance(f["actual"], list) else f["actual"]
                reason = (f"Host={host} 时服务端返回 {actual}，期望 {f['expected']}；"
                          f"说明请求没有落到正确的虚拟主机/上游，或防护配置未生效")
        elif f["check"] == "body_contains":
            reason = (f"返回体里没有找到标记 {f['expected']!r}，实际内容是 "
                      f"{evidence.get('body_excerpt', '')!r}")
        elif f["check"] == "tls_verify":
            reason = f"证书校验未通过：{evidence.get('tls_error')}"
        elif f["check"] in ("cert_cn", "cert_san_contains"):
            cert = evidence.get("cert") or {}
            reason = (f"拿到的证书 CN={cert.get('subject_cn')!r} SAN={cert.get('san')}，"
                      f"不包含期望的 {f['expected']!r}")
        elif f["check"] == "no_response":
            reason = ("目标没有返回任何 HTTP 响应（连接被丢弃或静默关闭）；"
                      "这是目标级丢弃的典型指纹，而不是端口不通")
        elif f["check"] == "proxy_connect":
            reason = (f"代理对 CONNECT 返回 {f['actual']}（期望 200 建立隧道）；"
                      f"检查 forward_proxy.allow_connect 是否放行了目标主机")
        elif f["check"] == "dns_ttl_max":
            reason = (f"DNS 记录 TTL 为 {f['actual']} 秒，期望不超过 {f['expected']} 秒；"
                      f"记录改对了，客户端也会按旧 TTL 继续缓存")
        elif f["check"].startswith("dns_"):
            reason = f"DNS 应答为 {f['actual']}，期望 {f['expected']}"
            if evidence.get("dns_cnames"):
                reason += f"；注意应答里是 CNAME → {evidence['dns_cnames']}，不是 A 记录"
        else:
            reason = f"{f['check']} 不匹配：实际 {f['actual']}，期望 {f['expected']}"
    else:
        reason = "全部检查通过"

    return {"name": spec["name"], "ok": ok, "checks": checks,
            "evidence": evidence, "reason": reason}
