"""判定编排：跑探针、写证据、算星级、生成复盘。"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

from .prober import run_probe


def _effective(spec: dict, backend: str) -> dict:
    """Docker 后端下用 docker 覆盖项（实验网内 IP / 端口）。"""
    if backend == "docker" and spec.get("docker"):
        merged = dict(spec)
        merged.update(spec["docker"])
        return merged
    return spec


def judge_level(level: dict, workspace: Path, backend: str = "python",
                hints_used: int = 0, attempts: int = 1) -> dict[str, Any]:
    probes = []
    for raw in level["success"]["probes"]:
        spec = _effective(raw, backend)
        if backend == "docker" and spec.get("in_lab"):
            from game.lab.backend import run_probe_in_lab
            result = run_probe_in_lab(level["id"], spec, workspace)
        else:
            result = run_probe(spec, workspace)
        probes.append(result)

    passed = all(p["ok"] for p in probes)
    stars = 0
    if passed:
        stars = 3 - (1 if hints_used > 0 else 0) - (1 if attempts > 2 else 0)
        stars = max(1, stars)

    record = {
        "ts": dt.datetime.now().isoformat(timespec="seconds"),
        "level": level["id"],
        "passed": passed,
        "stars": stars,
        "attempts": attempts,
        "hints_used": hints_used,
        "probes": probes,
    }
    evidence_file = workspace / "evidence.jsonl"
    with evidence_file.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def render_markdown(level: dict, record: dict) -> str:
    """把一次验证结果渲染成可导出的复盘 markdown。"""
    lines = [f"# {level['id']} {level['title']}", "",
             f"**结果**：{'通过' if record['passed'] else '未通过'}"
             f"（{record['stars']} 星 · 提示 {record['hints_used']} 次 · 尝试 {record['attempts']} 次）",
             "", "## 探针与证据", ""]
    for p in record["probes"]:
        mark = "✅" if p["ok"] else "❌"
        lines.append(f"### {mark} {p['name']}")
        lines.append(f"- 结论：{p['reason']}")
        ev = p["evidence"]
        if ev.get("request"):
            lines.append("```http")
            lines.append(ev["request"])
            if ev.get("status_line"):
                lines.append(ev["status_line"])
            if ev.get("body_excerpt"):
                lines.append("")
                lines.append(ev["body_excerpt"])
            lines.append("```")
        if ev.get("cert"):
            c = ev["cert"]
            lines.append(f"- 证书：CN={c.get('subject_cn')} SAN={c.get('san')} "
                         f"有效期至 {c.get('not_after')}")
        if ev.get("dns_answers"):
            lines.append(f"- DNS A 记录：{ev['dns_answers']}")
        lines.append("")
    lines += ["## 知识点", ""]
    for c in level["debrief"]["concepts"]:
        lines.append(f"- {c}")
    lines += ["", "## 复盘问题", ""]
    for q in level["debrief"]["questions"]:
        lines.append(f"- {q}")
    lines += ["", f"> 现实对应事故：{level['debrief']['incident']}", ""]
    return "\n".join(lines)
# 注：部分内容可能由AI生成
