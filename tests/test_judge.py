"""判定器双向用例：正确 → 必须通过；故意改坏 → 必须失败。

全部使用真实 TCP/TLS/HTTP/DNS 请求，不 mock 网络。
"""
import pytest
import yaml

from game import state
from game.judge.verdict import judge_level
from game.lab.backend import PythonBackend
from game.lab.certs import ensure_certs, issue_leaf


@pytest.fixture(scope="module")
def backend():
    ensure_certs()
    b = PythonBackend()
    yield b
    b.stop()


def _ws(level_id, session):
    level = state.load_level(level_id)
    return level, state.create_workspace(level, session)


def _edit(ws, mutate):
    cfg = state.read_config(ws)
    mutate(cfg)
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def test_level1_fix_passes_and_break_fails(backend):
    level, ws = _ws("01-host-vhost", "t1")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False

        _edit(ws, lambda c: c["edge"]["http"].__setitem__("default_vhost", None))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True

        # 故意改坏：默认站点又吞回去了
        _edit(ws, lambda c: c["edge"]["http"].__setitem__("default_vhost", "beta"))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is False
    finally:
        backend.stop()


def test_level2_remove_blackhole_passes(backend):
    level, ws = _ws("02-dns-blackhole", "t2")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["dns"]["records"].__setitem__("app.lab", ["127.0.0.1"]))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level3_sni_cert_must_match(backend):
    level, ws = _ws("03-sni-routing", "t3")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["edge"]["https"]["sni"].__setitem__(
            "beta.lab", {"cert": "certs/beta.pem", "key": "certs/beta-key.pem"}))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level4_reissue_cert_with_san(backend):
    level, ws = _ws("04-cert-mismatch", "t4")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        issue_leaf("api.sub.lab.local", ["api.sub.lab.local"],
                   ws / "certs" / "api-sub.pem", ws / "certs" / "api-sub-key.pem")
        _edit(ws, lambda c: c["edge"]["https"]["sni"].__setitem__(
            "api.sub.lab.local", {"cert": "certs/api-sub.pem", "key": "certs/api-sub-key.pem"}))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level5_switch_upstream(backend):
    level, ws = _ws("05-proxy-upstream", "t5")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["edge"]["http"]["vhosts"]["api"].__setitem__("proxy_to", "backup"))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level6_connect_acl(backend):
    level, ws = _ws("06-connect-tunnel", "t6")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["forward_proxy"].__setitem__("allow_connect", ["backend.lab"]))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level7_port_conflict(backend):
    level, ws = _ws("07-port-conflict", "t7")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["edge"]["http"].__setitem__("listen", "127.0.0.1:8089"))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level8_ttl_and_record(backend):
    level, ws = _ws("08-dns-ttl", "t8")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["dns"]["records"].__setitem__(
            "cache.lab", {"ips": ["127.0.0.1"], "ttl": 30}))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
        # 故意只改 IP 不降 TTL → 必须仍然失败
        _edit(ws, lambda c: c["dns"]["records"].__setitem__(
            "cache.lab", {"ips": ["127.0.0.1"], "ttl": 300}))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is False
    finally:
        backend.stop()


def test_level9_proxy_timeout(backend):
    level, ws = _ws("09-proxy-timeout", "t9")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["edge"]["http"].__setitem__("proxy_timeout", 5))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level10_rate_limit(backend):
    level, ws = _ws("10-rate-limit", "t10")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["edge"]["http"]["vhosts"]["api"].__setitem__(
            "rate_limit", {"limit": 100, "per_seconds": 60}))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level11_suffix_acl_bypass(backend):
    level, ws = _ws("11-acl-bypass", "t11")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["forward_proxy"].__setitem__("match", "exact"))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level12_host_header_injection(backend):
    level, ws = _ws("12-host-header-injection", "t12")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["edge"]["http"]["vhosts"]["app"].__setitem__(
            "canonical_host", "app.lab"))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level13_path_traversal(backend):
    level, ws = _ws("13-path-traversal", "t13")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["edge"]["http"]["vhosts"]["app"].__setitem__(
            "unsafe_path_join", False))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level14_cors(backend):
    level, ws = _ws("14-cors-misconfig", "t14")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["edge"]["http"]["vhosts"]["api"].__setitem__(
            "cors", {"allow_origins": ["https://app.lab"], "allow_credentials": False}))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level15_dangling_cname(backend):
    level, ws = _ws("15-dangling-cname", "t15")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["dns"]["records"].__setitem__("sub.lab.local", ["127.0.0.1"]))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level16_expired_cert(backend):
    level, ws = _ws("16-expired-cert", "t16")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        issue_leaf("expired.lab", ["expired.lab"],
                   ws / "certs" / "fresh.pem", ws / "certs" / "fresh-key.pem")
        _edit(ws, lambda c: c["edge"]["https"]["sni"].__setitem__(
            "expired.lab", {"cert": "certs/fresh.pem", "key": "certs/fresh-key.pem"}))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level17_target_level_drop(backend):
    level, ws = _ws("17-target-drop", "t17")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        def fix(c):
            c["firewall"]["blocked"] = ["bad.cdn.lab"]
            c["firewall"]["match"] = "exact"
        _edit(ws, fix)
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
        # 只放行不保留拦截：bad 必须仍然被丢，否则不算修好
        def break_it(c):
            c["firewall"]["blocked"] = []
        _edit(ws, break_it)
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is False
    finally:
        backend.stop()


def test_level18_egress_switch(backend):
    level, ws = _ws("18-egress-switch", "t18")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["client"].__setitem__("egress", "cellular"))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level19_ap_policy_consistency(backend):
    level, ws = _ws("19-ap-policy", "t19")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["firewalls"]["ap2"].__setitem__("blocked", ["bad.cdn.lab"]))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level20_ghost_ns(backend):
    level, ws = _ws("20-ghost-ns", "t20")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["dns"]["records"].__setitem__("dns2.lab", ["127.0.0.1"]))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level21_axfr_must_be_refused(backend):
    level, ws = _ws("21-axfr", "t21")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["dns"].__setitem__("axfr_allowed", False))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level22_cookie_flags(backend):
    level, ws = _ws("22-cookie-flags", "t22")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["edge"]["http"]["vhosts"]["app"].__setitem__(
            "cookie", {"name": "JSESSIONID", "secure": True, "same_site": "Lax"}))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level23_zombie_tls(backend):
    level, ws = _ws("23-zombie-tls", "t23")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["edge"]["https"]["vhosts"].__setitem__(
            "app", {"server_names": ["app.lab"], "root": "sites/app"}))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level24_pcap_parser(backend):
    level, ws = _ws("24-pcap-parser", "t24")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        text = state.read_file(ws, "analyze.py")
        state.write_file(ws, "analyze.py",
                         text.replace("base = isn  #", "base = isn + 1  #"))
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level25_ai_gateway_auth(backend):
    level, ws = _ws("25-ai-gateway", "t25")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["edge"]["http"]["vhosts"]["gateway"]["ai_gateway"].__setitem__(
            "auth_required", True))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level26_agent_change_audit(backend):
    level, ws = _ws("26-agent-change-audit", "t26")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        def fix(c):
            c["dns"]["axfr_allowed"] = False
            c["edge"]["http"]["vhosts"]["api"]["cors"] = {
                "allow_origins": ["https://app.lab"], "allow_credentials": False}
        _edit(ws, fix)
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
        # 粗暴回滚（连正确变更一起删）必须失败
        def nuke(c):
            c["edge"]["http"]["vhosts"].pop("newapp", None)
        _edit(ws, nuke)
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is False
    finally:
        backend.stop()


def test_level27_mcp_auth_and_tools(backend):
    level, ws = _ws("27-mcp-auth", "t27")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        def fix(c):
            c["edge"]["http"]["vhosts"]["mcp"]["mcp"]["auth_required"] = True
            c["edge"]["http"]["vhosts"]["mcp"]["mcp"]["tools"] = ["read_status"]
        _edit(ws, fix)
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level28_ssrf_guard(backend):
    level, ws = _ws("28-ssrf-guard", "t28")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["edge"]["http"]["vhosts"]["fetch"]["fetcher"].__setitem__(
            "allowed_hosts", ["localhost"]))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level29_pickle_deserialization(backend):
    level, ws = _ws("29-order-import-rce", "t29")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["edge"]["http"]["vhosts"]["shop"]["import"].__setitem__(
            "allow_pickle", False))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
        # 故意改回危险开关必须失败
        _edit(ws, lambda c: c["edge"]["http"]["vhosts"]["shop"]["import"].__setitem__(
            "allow_pickle", True))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is False
    finally:
        backend.stop()


def test_level30_csrf_transfer(backend):
    level, ws = _ws("30-csrf-transfer", "t30")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        def fix(c):
            c["edge"]["http"]["vhosts"]["bank"]["csrf"]["check_origin"] = True
            c["edge"]["http"]["vhosts"]["bank"]["cookie"]["same_site"] = "Lax"
        _edit(ws, fix)
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level31_jwt_alg_none(backend):
    level, ws = _ws("31-jwt-none", "t31")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["edge"]["http"]["vhosts"]["drive"]["jwt"].__setitem__(
            "allow_none", False))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level32_sql_login_bypass(backend):
    level, ws = _ws("32-sql-login-bypass", "t32")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["edge"]["http"]["vhosts"]["crm"]["sql"].__setitem__(
            "mode", "parameterized"))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()


def test_level33_command_injection(backend):
    level, ws = _ws("33-command-injection", "t33")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False
        _edit(ws, lambda c: c["edge"]["http"]["vhosts"]["gw"]["diag"].__setitem__(
            "mode", "safe"))
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True
    finally:
        backend.stop()
# 注：部分内容可能由AI生成
