"""毕业项目：验收规格合法，且至少两个项目能被参考实现满足。"""
import shutil
from pathlib import Path

import yaml

from game import state
from game.acceptance import load_spec, run_acceptance
from game.lab.backend import PythonBackend
from game.lab.certs import ensure_certs
from game.lab.edge import DNSServer

PROJECTS = Path(__file__).resolve().parent.parent / "projects"


def test_all_acceptance_specs_are_valid():
    for spec_path in sorted(PROJECTS.glob("*/acceptance.yaml")):
        spec = load_spec(spec_path)
        assert spec.get("id") and spec.get("title"), spec_path
        for probe in spec["probes"]:
            assert probe.get("kind") in {"tcp", "http", "https", "dns", "connect", "script"}
            assert probe.get("name"), (spec_path, probe)


def test_p6_acceptance_is_satisfiable(tmp_path):
    ensure_certs()
    level = state.load_level("24-pcap-parser")
    analyzer = level["workspace"]["analyze.py"].replace(
        "base = isn  #", "base = isn + 1  #")
    (tmp_path / "pcap_analyze.py").write_text(analyzer, encoding="utf-8")
    (tmp_path / "fixtures").mkdir()
    shutil.copy(PROJECTS / "06-pcap-analyzer" / "fixtures" / "sample.pcap",
                tmp_path / "fixtures" / "sample.pcap")
    report = run_acceptance(PROJECTS / "06-pcap-analyzer" / "acceptance.yaml", tmp_path)
    assert report["passed"], [(r["name"], r["reason"]) for r in report["results"]]


def test_p1_acceptance_is_satisfiable():
    ensure_certs()
    server = DNSServer("127.0.0.1:5390", {
        "app.project.lab": ["127.0.0.1"],
        "alias.project.lab": {"cname": "app.project.lab"},
        "project.lab": {"ns": ["ns1.project.lab", "ns2.project.lab"]},
    }, axfr_allowed=False)
    server.start()
    server.wait_ready(3)
    try:
        report = run_acceptance(PROJECTS / "01-dns-server" / "acceptance.yaml", Path("."))
        assert report["passed"], [(r["name"], r["reason"]) for r in report["results"]]
    finally:
        server.stop()
# 注：部分内容可能由AI生成
