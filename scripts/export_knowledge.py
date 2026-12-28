"""把 NetOps Quest 的关卡复盘与文档导出为结构化知识文件（RAG / SFT 可用）。

用法（在项目 .venv 下运行）：
    python scripts/export_knowledge.py [项目根目录]

产物（默认写入 <项目根目录>/knowledge_export/）：
    netops_debrief_structured.json  全部关卡结构化汇总
    netops_rag_chunks.jsonl         RAG 切片（关卡 + 文档）
    netops_sft_qa.jsonl             问答与排障链路样本（Alpaca 风格）
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import yaml


def _probe_line(p: dict) -> str:
    bits = [f"{p.get('name', '?')}: {p.get('kind', '?')}"]
    for k in ("host", "port", "expect_status", "expect_body", "sni", "expect_connect_fail"):
        if k in p:
            bits.append(f"{k}={p[k]}")
    return "  - " + ", ".join(bits)


def load_levels(core: Path) -> list[dict]:
    out = []
    for p in sorted((core / "levels").glob("*/level.yaml")):
        d = yaml.safe_load(p.read_text(encoding="utf-8"))
        d["_source"] = f"levels/{p.parent.name}/level.yaml"
        out.append(d)
    return out


def build_level_chunk(lv: dict) -> dict:
    lid = lv["id"]
    db = lv.get("debrief") or {}
    faults = [f.get("desc", "") for f in (lv.get("faults") or [])]
    hints = lv.get("hints") or []
    concepts = db.get("concepts") or []
    questions = db.get("questions") or []
    probes = (lv.get("success") or {}).get("probes") or []
    nodes = [f"{n.get('label', '')} ({n.get('ip', '')})" for n in (lv.get("topology") or {}).get("nodes") or []]

    topo = ((lv.get("topology") or {}).get("summary") or "").strip().rstrip("。；")
    fix = re.sub(r"^答案[：:]\s*", "", hints[2]) if len(hints) > 2 else ""
    lines = [
        f"【关卡】{lid} · {lv.get('title', '')}",
        f"【故障场景】{(lv.get('story') or '').strip()}",
        "【已注入故障】" + "；".join(faults),
        f"【拓扑】{topo}" + ("；节点：" + "，".join(nodes) if nodes else ""),
        "【排查提示】\n" + "\n".join(f"{i+1}. {h}" for i, h in enumerate(hints[:2])),
        f"【根因与修复】{fix}",
        "【知识点】" + " ".join(f"- {c}" for c in concepts),
        "【验证探针】" + ("\n" + "\n".join(_probe_line(p) for p in probes) if probes else "无"),
        "【复盘问题】" + " ".join(f"- {q}" for q in questions),
        f"【现实对应事故】{db.get('incident', '')}",
    ]
    text = "\n".join(lines)
    return {
        "id": f"level-{lid}",
        "type": "level_debrief",
        "source": lv["_source"],
        "title": f"{lid} · {lv.get('title', '')}",
        "text": text,
        "metadata": {
            "level_id": lid,
            "title": lv.get("title", ""),
            "faults": faults,
            "concepts": concepts,
            "questions": questions,
            "incident": db.get("incident", ""),
            "hints": hints,
            "probes": probes,
        },
    }


def split_markdown(path: Path, rel: str, limit: int = 1200) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    sections = re.split(r"(?m)^(?=#{1,3} )", text)
    chunks: list[dict] = []
    buf = ""
    heading = path.stem
    for sec in sections:
        sec = sec.strip()
        if not sec:
            continue
        first = sec.splitlines()[0]
        if first.startswith("#"):
            heading = first.lstrip("# ").strip()
        if len(buf) + len(sec) > limit and buf:
            chunks.append(buf)
            buf = ""
        buf = (buf + "\n\n" + sec).strip() if buf else sec
    if buf:
        chunks.append(buf)
    return [
        {
            "id": f"doc-{path.stem}-{i+1:02d}",
            "type": "docs",
            "source": rel,
            "title": f"{path.stem} · {heading}",
            "text": c,
            "metadata": {"doc": path.stem, "section": heading},
        }
        for i, c in enumerate(chunks)
    ]


def build_sft(lv: dict) -> list[dict]:
    lid = lv["id"]
    db = lv.get("debrief") or {}
    faults = [f.get("desc", "") for f in (lv.get("faults") or [])]
    hints = lv.get("hints") or []
    concepts = db.get("concepts") or []
    probes = (lv.get("success") or {}).get("probes") or []
    scenario = (lv.get("story") or "").strip()
    fix = re.sub(r"^答案[：:]\s*", "", hints[2]) if len(hints) > 2 else ""
    probe_lines = "\n".join(_probe_line(p) for p in probes)

    fix_output = "\n".join([
        "【诊断思路】\n" + "\n".join(f"{i+1}. {h}" for i, h in enumerate(hints[:2])),
        "【已注入故障】" + "；".join(faults),
        "【根因与修复】" + fix,
        "【验证方法】\n" + probe_lines if probe_lines else "【验证方法】按关卡探针要求复核。",
        "【知识点】\n" + "\n".join(f"- {c}" for c in concepts),
        "【现实对应事故】" + db.get("incident", ""),
    ])
    records = [{
        "id": f"sft-{lid}-fix",
        "instruction": "你是资深运维排障助手。根据下面的故障场景，给出诊断思路、根因、修复步骤和验证方法。\n\n" + scenario,
        "input": "",
        "output": fix_output,
        "metadata": {"level_id": lid, "type": "troubleshooting_chain", "source": lv["_source"]},
    }]

    for i, q in enumerate(db.get("questions") or []):
        ans = "\n".join(
            [f"- {c}" for c in concepts]
            + ([f"现实事故参考：{db['incident']}"] if db.get("incident") else [])
            + ([f"操作参考：{fix}"] if "怎么" in q or "如何" in q or "命令" in q else [])
        )
        records.append({
            "id": f"sft-{lid}-qa{i+1}",
            "instruction": q,
            "input": f"背景：{lv.get('title', '')}；故障：{'；'.join(faults)}",
            "output": ans,
            "metadata": {
                "level_id": lid,
                "type": "debrief_qa",
                "source": lv["_source"],
                "answer_basis": ["debrief.concepts", "debrief.incident"],
            },
        })
    return records


def main() -> None:
    if len(sys.argv) >= 4:
        core, docs, out = (Path(a) for a in sys.argv[1:4])
    else:
        core = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
        docs = core
        out = core / "knowledge_export"
    out.mkdir(parents=True, exist_ok=True)
    levels = load_levels(core)

    structured = [
        {
            "id": lv["id"],
            "title": lv.get("title", ""),
            "story": (lv.get("story") or "").strip(),
            "topology": lv.get("topology") or {},
            "faults": lv.get("faults") or [],
            "hints": lv.get("hints") or [],
            "debrief": lv.get("debrief") or {},
            "probes": (lv.get("success") or {}).get("probes") or [],
            "source": lv["_source"],
        }
        for lv in levels
    ]
    (out / "netops_debrief_structured.json").write_text(
        json.dumps(structured, ensure_ascii=False, indent=2), encoding="utf-8")

    rag = [build_level_chunk(lv) for lv in levels]
    doc_root = docs / "docs" if (docs / "docs").is_dir() else docs
    for p in sorted(doc_root.rglob("*.md")):
        rag.extend(split_markdown(p, p.relative_to(core).as_posix() if p.is_relative_to(core) else p.name))
    with (out / "netops_rag_chunks.jsonl").open("w", encoding="utf-8") as fh:
        for r in rag:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    sft = [rec for lv in levels for rec in build_sft(lv)]
    with (out / "netops_sft_qa.jsonl").open("w", encoding="utf-8") as fh:
        for r in sft:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    print(f"levels={len(levels)} rag_chunks={len(rag)} sft_pairs={len(sft)}")
    print(f"rag_chars={sum(len(r['text']) for r in rag)} sft_chars={sum(len(r['output']) for r in sft)}")


if __name__ == "__main__":
    main()
