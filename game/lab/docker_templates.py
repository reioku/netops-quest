"""Docker 实验模板（按需生成到 var/templates/<level_id>/）。

模板由代码生成而不是提交一堆配置文件：可复现、少文件、改一处全生效。
只有 01–05 关提供 Docker 模式；06–33 关自动使用纯 Python 回退模式。
"""
from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent  # 仓库根目录
TPL_ROOT = ROOT / "var" / "templates"

COMPOSE = """services:
  edge:
    image: nginx:1.27-alpine
    volumes:
      - ./nginx/nginx.conf:/etc/nginx/nginx.conf:ro
      - ./sites:/sites:ro
      - ./certs:/certs:ro
    ports:
      - "{published}"
    networks:
      lab:
        ipv4_address: 10.66.0.10
  tools:
    image: netops-quest-tools:latest
    stdin_open: true
    working_dir: /lab
    volumes:
      - .:/lab
      - ${{GAME_ROOT}}/labs/_images/tools/issue-cert:/usr/local/bin/issue-cert:ro
    networks: [lab]
  judge:
    image: netops-quest-judge:latest
    volumes:
      - ${{GAME_ROOT}}/game:/app/game:ro
      - .:/lab:ro
    networks: [lab]
{extra}
networks:
  lab:
    driver: bridge
    ipam:
      config:
        - subnet: 10.66.0.0/24
"""

DNS_SERVICE = """  dns:
    image: coredns/coredns:1.11.3
    command: ["-conf", "/etc/coredns/Corefile"]
    volumes:
      - ./dns/Corefile:/etc/coredns/Corefile:ro
    ports:
      - "127.0.0.1:{dns_port}:53/udp"
    networks:
      lab:
        ipv4_address: 10.66.0.53
"""

BACKUP_SERVICE = """  backup:
    image: nginx:1.27-alpine
    volumes:
      - ./backup/nginx.conf:/etc/nginx/nginx.conf:ro
      - ./sites:/sites:ro
    networks:
      lab:
        ipv4_address: 10.66.0.11
"""

NGINX_HEAD = "events {}\nhttp {\n  include /etc/nginx/mime.types;\n  default_type text/html;\n"
NGINX_TAIL = "}\n"


def server_block(listen: str, names: str, root: str, extra: str = "", default: bool = False) -> str:
    default_flag = " default_server" if default else ""
    return (f"  server {{\n    listen {listen}{default_flag};\n"
            f"    server_name {names};\n{extra}"
            f"    root {root};\n    index index.html;\n  }}\n")


def ssl_extra(cert: str) -> str:
    return (f"    ssl_certificate /certs/{cert}.pem;\n"
            f"    ssl_certificate_key /certs/{cert}-key.pem;\n")


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def corefile(records: dict[str, list[str]]) -> str:
    lines = [".:53 {", "    errors", "    hosts {"]
    for name, ips in records.items():
        for ip in ips:
            lines.append(f"        {ip} {name}")
    lines += ["        ttl 30", "    }", "}"]
    return "\n".join(lines) + "\n"


def ensure_template(level_id: str) -> Path | None:
    """按需生成并返回模板目录；没有 Docker 模板的关卡返回 None。"""
    builders = {"01-host-vhost": _level01, "02-dns-blackhole": _level02,
                "03-sni-routing": _level03, "04-cert-mismatch": _level04,
                "05-proxy-upstream": _level05}
    builder = builders.get(level_id)
    if builder is None:
        return None
    target = TPL_ROOT / level_id
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    builder(target)
    return target


def _level01(tpl: Path) -> None:
    # 01 Host 虚拟主机
    tpl = TPL_ROOT / "01-host-vhost"
    _write(tpl / "docker-compose.yml", COMPOSE.format(published="127.0.0.1:8081:80", extra=""))
    _write(tpl / "nginx/nginx.conf",
          NGINX_HEAD
          + server_block("80", "_", "/sites/alpha", default=True)
          + server_block("80", "alpha.lab", "/sites/alpha")
          + server_block("80", "beta.lab", "/sites/beta")
          + NGINX_TAIL)



def _level02(tpl: Path) -> None:
    _write(tpl / "docker-compose.yml",
          COMPOSE.format(published="127.0.0.1:18082:80",
                         extra=DNS_SERVICE.format(dns_port=5353)))
    _write(tpl / "nginx/nginx.conf",
          NGINX_HEAD
          + server_block("80", "app.lab", "/sites/app")
          + "  server {\n    listen 80 default_server;\n    server_name _;\n"
            "    return 404;\n  }\n"
          + NGINX_TAIL)
    _write(tpl / "dns/Corefile", corefile({"app.lab": ["10.66.0.10", "10.66.0.250"]}))



def _level03(tpl: Path) -> None:
    _write(tpl / "docker-compose.yml",
          COMPOSE.format(published="127.0.0.1:8443:443",
                         extra=DNS_SERVICE.format(dns_port=5354)))
    _write(tpl / "nginx/nginx.conf",
          NGINX_HEAD
          + server_block("443 ssl", "alpha.lab", "/sites/alpha", ssl_extra("alpha"))
          + server_block("443 ssl", "beta.lab", "/sites/beta", ssl_extra("alpha"))
          + "  server {\n    listen 443 ssl default_server;\n    server_name _;\n"
            + ssl_extra("alpha") + "    return 404;\n  }\n"
          + NGINX_TAIL)
    _write(tpl / "dns/Corefile", corefile({"alpha.lab": ["10.66.0.10"],
                                          "beta.lab": ["10.66.0.10"]}))



def _level04(tpl: Path) -> None:
    _write(tpl / "docker-compose.yml",
          COMPOSE.format(published="127.0.0.1:8444:443",
                         extra=DNS_SERVICE.format(dns_port=5355)))
    _write(tpl / "nginx/nginx.conf",
          NGINX_HEAD
          + server_block("443 ssl", "api.sub.lab.local", "/sites/api", ssl_extra("wildcard"))
          + "  server {\n    listen 443 ssl default_server;\n    server_name _;\n"
            + ssl_extra("wildcard") + "    return 404;\n  }\n"
          + NGINX_TAIL)
    _write(tpl / "dns/Corefile", corefile({"api.sub.lab.local": ["10.66.0.10"]}))



def _level05(tpl: Path) -> None:
    _write(tpl / "docker-compose.yml",
          COMPOSE.format(published="127.0.0.1:8085:80", extra=BACKUP_SERVICE))
    _write(tpl / "nginx/nginx.conf",
          NGINX_HEAD
          + "  upstream api_backend {\n    server 10.66.0.250:80;\n  }\n"
          + "  server {\n    listen 80;\n    server_name api.lab;\n"
            "    location / {\n      proxy_pass http://api_backend;\n"
            "      proxy_set_header Host $host;\n    }\n  }\n"
          + "  server {\n    listen 80 default_server;\n    server_name _;\n"
            "    return 404;\n  }\n"
          + NGINX_TAIL)
    _write(tpl / "backup/nginx.conf",
          NGINX_HEAD + server_block("80", "_", "/sites/backup", default=True) + NGINX_TAIL)


# 注：部分内容可能由AI生成
