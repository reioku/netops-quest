"""毕业项目验收：用与关卡相同的真实探针，验收闯关者自己开发的服务。

验收规格（acceptance.yaml）与关卡探针同一套 schema：
    probes: [{name, kind, ...}]
可选 setup: [[命令, 参数...], ...]（在项目目录里先执行，例如启动依赖）。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import yaml

from game.judge.prober import run_probe


def load_spec(path: Path) -> dict:
    spec = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not spec.get("probes"):
        raise ValueError(f"{path}: 验收规格缺少 probes")
    return spec


def run_setup(spec: dict, workspace: Path) -> list[str]:
    logs = []
    for cmd in spec.get("setup", []) or []:
        if cmd and cmd[0] == "python":
            cmd = [sys.executable, *cmd[1:]]
        proc = subprocess.run(cmd, cwd=str(workspace), capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=60)
        logs.append((proc.stdout or "") + (proc.stderr or ""))
        if proc.returncode != 0:
            break
    return logs


def run_acceptance(spec_path: Path, workspace: Path, timeout: float = 5.0) -> dict:
    spec = load_spec(spec_path)
    workspace = Path(workspace).resolve()
    setup_logs = run_setup(spec, workspace)
    results = []
    for probe in spec["probes"]:
        probe = dict(probe)
        probe.setdefault("timeout", timeout)
        result = run_probe(probe, workspace)
        failed = [c for c in result.get("checks", []) if not c.get("pass")]
        if failed:
            first = failed[0]
            reason = (f"{first.get('check')} 不匹配："
                      f"期望 {first.get('expected')}，实际 {first.get('actual')}")
        else:
            reason = ""
        results.append({
            "name": probe.get("name", probe.get("kind")),
            "ok": bool(result.get("ok", False)),
            "reason": reason,
            "checks": result.get("checks", []),
            "evidence": result.get("evidence", {}),
        })
    passed = all(r["ok"] for r in results)
    return {
        "id": spec.get("id", spec_path.parent.name),
        "title": spec.get("title", ""),
        "passed": passed,
        "results": results,
        "setup_logs": setup_logs,
    }


def format_report(report: dict) -> str:
    lines = [f"项目 {report['id']} · {report['title']}",
             "=" * 60]
    for item in report["results"]:
        mark = "PASS" if item["ok"] else "FAIL"
        lines.append(f"[{mark}] {item['name']}")
        if not item["ok"]:
            lines.append(f"       {item['reason']}")
    lines.append("=" * 60)
    lines.append("验收通过" if report["passed"] else "验收未通过")
    return "\n".join(lines)
# 注：部分内容可能由AI生成
