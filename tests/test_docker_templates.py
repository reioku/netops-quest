"""Docker 模板生成：结构、YAML 合法性、服务齐全。"""
import yaml

from game.lab.docker_templates import ensure_template


def test_templates_generate_for_levels_1_to_5():
    for level_id in ("01-host-vhost", "02-dns-blackhole", "03-sni-routing",
                     "04-cert-mismatch", "05-proxy-upstream"):
        tpl = ensure_template(level_id)
        assert tpl is not None, level_id
        compose = yaml.safe_load((tpl / "docker-compose.yml").read_text(encoding="utf-8"))
        services = compose["services"]
        assert {"edge", "tools", "judge"} <= set(services), level_id
        assert (tpl / "nginx" / "nginx.conf").exists(), level_id
        # 只监听 127.0.0.1
        for service in services.values():
            for port in service.get("ports", []):
                assert str(port).startswith("127.0.0.1:"), (level_id, port)


def test_dns_levels_ship_corefile():
    for level_id in ("02-dns-blackhole", "03-sni-routing", "04-cert-mismatch"):
        tpl = ensure_template(level_id)
        assert (tpl / "dns" / "Corefile").exists(), level_id


def test_advanced_levels_have_no_docker_template():
    for level_id in ("06-connect-tunnel", "17-target-drop", "24-pcap-parser"):
        assert ensure_template(level_id) is None, level_id
# 注：部分内容可能由AI生成
