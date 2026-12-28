"""全关卡冒烟：每关先判定（应失败），再应用标准修复，判定（应通过）。"""
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from game import state
from game.judge.verdict import judge_level
from game.lab.backend import PythonBackend
from game.lab.certs import ensure_certs, issue_leaf


def fix_01(ws):
    cfg = state.read_config(ws)
    cfg["edge"]["http"]["default_vhost"] = None
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_02(ws):
    cfg = state.read_config(ws)
    cfg["dns"]["records"]["app.lab"] = ["127.0.0.1"]
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_03(ws):
    cfg = state.read_config(ws)
    cfg["edge"]["https"]["sni"]["beta.lab"] = {
        "cert": "certs/beta.pem", "key": "certs/beta-key.pem"}
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_04(ws):
    issue_leaf("api.sub.lab.local", ["api.sub.lab.local"],
               ws / "certs" / "api-sub.pem", ws / "certs" / "api-sub-key.pem")
    cfg = state.read_config(ws)
    cfg["edge"]["https"]["sni"]["api.sub.lab.local"] = {
        "cert": "certs/api-sub.pem", "key": "certs/api-sub-key.pem"}
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_05(ws):
    cfg = state.read_config(ws)
    cfg["edge"]["http"]["vhosts"]["api"]["proxy_to"] = "backup"
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_06(ws):
    cfg = state.read_config(ws)
    cfg["forward_proxy"]["allow_connect"] = ["backend.lab"]
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_07(ws):
    cfg = state.read_config(ws)
    cfg["edge"]["http"]["listen"] = "127.0.0.1:8089"
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_08(ws):
    cfg = state.read_config(ws)
    cfg["dns"]["records"]["cache.lab"] = {"ips": ["127.0.0.1"], "ttl": 30}
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_09(ws):
    cfg = state.read_config(ws)
    cfg["edge"]["http"]["proxy_timeout"] = 5
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_10(ws):
    cfg = state.read_config(ws)
    cfg["edge"]["http"]["vhosts"]["api"]["rate_limit"] = {"limit": 100, "per_seconds": 60}
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_11(ws):
    cfg = state.read_config(ws)
    cfg["forward_proxy"]["match"] = "exact"
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_12(ws):
    cfg = state.read_config(ws)
    cfg["edge"]["http"]["vhosts"]["app"]["canonical_host"] = "app.lab"
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_13(ws):
    cfg = state.read_config(ws)
    cfg["edge"]["http"]["vhosts"]["app"]["unsafe_path_join"] = False
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_14(ws):
    cfg = state.read_config(ws)
    cfg["edge"]["http"]["vhosts"]["api"]["cors"] = {
        "allow_origins": ["https://app.lab"], "allow_credentials": False}
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_15(ws):
    cfg = state.read_config(ws)
    cfg["dns"]["records"]["sub.lab.local"] = ["127.0.0.1"]
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_16(ws):
    issue_leaf("expired.lab", ["expired.lab"],
               ws / "certs" / "fresh.pem", ws / "certs" / "fresh-key.pem")
    cfg = state.read_config(ws)
    cfg["edge"]["https"]["sni"]["expired.lab"] = {
        "cert": "certs/fresh.pem", "key": "certs/fresh-key.pem"}
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_17(ws):
    cfg = state.read_config(ws)
    cfg["firewall"]["blocked"] = ["bad.cdn.lab"]
    cfg["firewall"]["match"] = "exact"
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_18(ws):
    cfg = state.read_config(ws)
    cfg["client"]["egress"] = "cellular"
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_19(ws):
    cfg = state.read_config(ws)
    cfg["firewalls"]["ap2"]["blocked"] = ["bad.cdn.lab"]
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_20(ws):
    cfg = state.read_config(ws)
    cfg["dns"]["records"]["dns2.lab"] = ["127.0.0.1"]
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_21(ws):
    cfg = state.read_config(ws)
    cfg["dns"]["axfr_allowed"] = False
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_22(ws):
    cfg = state.read_config(ws)
    cfg["edge"]["http"]["vhosts"]["app"]["cookie"] = {
        "name": "JSESSIONID", "secure": True, "same_site": "Lax"}
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_23(ws):
    cfg = state.read_config(ws)
    cfg["edge"]["https"]["vhosts"]["app"] = {"server_names": ["app.lab"], "root": "sites/app"}
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_24(ws):
    text = state.read_file(ws, "analyze.py")
    state.write_file(ws, "analyze.py", text.replace("base = isn  #", "base = isn + 1  #"))


def fix_25(ws):
    cfg = state.read_config(ws)
    cfg["edge"]["http"]["vhosts"]["gateway"]["ai_gateway"]["auth_required"] = True
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_26(ws):
    cfg = state.read_config(ws)
    cfg["dns"]["axfr_allowed"] = False
    cfg["edge"]["http"]["vhosts"]["api"]["cors"] = {
        "allow_origins": ["https://app.lab"], "allow_credentials": False}
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_27(ws):
    cfg = state.read_config(ws)
    cfg["edge"]["http"]["vhosts"]["mcp"]["mcp"]["auth_required"] = True
    cfg["edge"]["http"]["vhosts"]["mcp"]["mcp"]["tools"] = ["read_status"]
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_28(ws):
    cfg = state.read_config(ws)
    cfg["edge"]["http"]["vhosts"]["fetch"]["fetcher"]["allowed_hosts"] = ["localhost"]
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_29(ws):
    cfg = state.read_config(ws)
    cfg["edge"]["http"]["vhosts"]["shop"]["import"]["allow_pickle"] = False
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_30(ws):
    cfg = state.read_config(ws)
    cfg["edge"]["http"]["vhosts"]["bank"]["csrf"]["check_origin"] = True
    cfg["edge"]["http"]["vhosts"]["bank"]["cookie"]["same_site"] = "Lax"
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_31(ws):
    cfg = state.read_config(ws)
    cfg["edge"]["http"]["vhosts"]["drive"]["jwt"]["allow_none"] = False
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_32(ws):
    cfg = state.read_config(ws)
    cfg["edge"]["http"]["vhosts"]["crm"]["sql"]["mode"] = "parameterized"
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


def fix_33(ws):
    cfg = state.read_config(ws)
    cfg["edge"]["http"]["vhosts"]["gw"]["diag"]["mode"] = "safe"
    state.write_config(ws, yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))


FIXES = {"01-host-vhost": fix_01, "02-dns-blackhole": fix_02, "03-sni-routing": fix_03,
         "04-cert-mismatch": fix_04, "05-proxy-upstream": fix_05,
         "06-connect-tunnel": fix_06, "07-port-conflict": fix_07,
         "08-dns-ttl": fix_08, "09-proxy-timeout": fix_09, "10-rate-limit": fix_10,
         "11-acl-bypass": fix_11, "12-host-header-injection": fix_12,
         "13-path-traversal": fix_13, "14-cors-misconfig": fix_14,
         "15-dangling-cname": fix_15, "16-expired-cert": fix_16,
         "17-target-drop": fix_17, "18-egress-switch": fix_18, "19-ap-policy": fix_19,
         "20-ghost-ns": fix_20, "21-axfr": fix_21, "22-cookie-flags": fix_22,
         "23-zombie-tls": fix_23, "24-pcap-parser": fix_24,
         "25-ai-gateway": fix_25, "26-agent-change-audit": fix_26,
         "27-mcp-auth": fix_27, "28-ssrf-guard": fix_28,
         "29-order-import-rce": fix_29, "30-csrf-transfer": fix_30,
         "31-jwt-none": fix_31, "32-sql-login-bypass": fix_32,
         "33-command-injection": fix_33}


def main() -> int:
    ensure_certs()
    backend = PythonBackend()
    failed = []
    for level_id, fix in FIXES.items():
        level = state.load_level(level_id)
        ws = state.create_workspace(level, "smoke")
        backend.start(level, ws)
        try:
            before = judge_level(level, ws, "python")
            fix(ws)
            backend.reload(ws)
            after = judge_level(level, ws, "python")
        finally:
            backend.stop()
        print(f"\n== {level_id}: 修复前 {before['passed']} → 修复后 {after['passed']}")
        for p in before["probes"]:
            print(f"   [前] {p['ok']} {p['name']}: {p['reason']}")
        for p in after["probes"]:
            print(f"   [后] {p['ok']} {p['name']}: {p['reason']}")
        if before["passed"] or not after["passed"]:
            failed.append(level_id)
    print("\n失败的关卡:", failed or "无")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
