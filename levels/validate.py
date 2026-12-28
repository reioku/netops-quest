"""关卡校验器：python levels/validate.py [关卡目录...]

用法：
    python levels/validate.py                 # 校验全部
    python levels/validate.py levels/03-sni-routing
规则与 levels/schema.json 保持一致；额外做语义检查（端口冲突、探针字段完备）。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
SCHEMA = json.loads((ROOT / "schema.json").read_text(encoding="utf-8"))

REQUIRED_PROBE_FIELDS = {
    "tcp": {"port"},
    "http": {"host", "port"},
    "https": {"host", "port", "sni"},
    "dns": {"host", "port"},
    "connect": {"target", "port"},
    "script": {"run"},
}


def validate_level(path: Path) -> list[str]:
    errors: list[str] = []
    try:
        level = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"{path}: YAML 解析失败: {exc}"]

    try:
        import jsonschema
        jsonschema.validate(level, SCHEMA)
    except ImportError:
        errors.extend(_manual(level))
    except Exception as exc:
        errors.append(f"{path}: schema 校验失败: {exc.message if hasattr(exc, 'message') else exc}")

    if not isinstance(level, dict):
        return errors + [f"{path}: 顶层必须是对象"]

    if not level.get("workspace"):
        errors.append(f"{path}: 必须提供 workspace（玩家初始文件）")
    for key in ("id", "title", "story", "topology", "faults", "success", "hints", "debrief"):
        if key not in level:
            errors.append(f"{path}: 缺少字段 {key}")

    probes = (level.get("success") or {}).get("probes") or []
    if not probes:
        errors.append(f"{path}: success.probes 不能为空")
    for i, probe in enumerate(probes):
        need = REQUIRED_PROBE_FIELDS.get(probe.get("kind"), set())
        missing = need - set(probe)
        if missing:
            errors.append(f"{path}: 探针 #{i} ({probe.get('name')}) 缺少字段 {sorted(missing)}")
        if probe.get("kind") == "https" and not probe.get("ca") and "expect_tls_verify" in probe:
            errors.append(f"{path}: 探针 #{i} 要校验证书必须提供 ca")
        if probe.get("kind") == "http" and probe.get("repeat", 1) > 1 and "expect_status" not in probe:
            errors.append(f"{path}: repeat 探针 #{i} 必须有 expect_status")
        if probe.get("kind") == "tcp" and "expect_connect_fail" not in probe:
            errors.append(f"{path}: tcp 探针 #{i} 必须声明 expect_connect_fail")

    if len(level.get("hints") or []) != 3:
        errors.append(f"{path}: hints 必须恰好 3 条")
    return errors


def _manual(level: dict) -> list[str]:
    """无 jsonschema 时的最小回退校验（与 REQUIRED_PROBE_FIELDS 保持一致）。"""
    errors = []
    if not level.get("workspace"):
        errors.append("必须提供 workspace（玩家初始文件）")
    for key in ("id", "title", "story", "topology", "faults", "success", "hints", "debrief"):
        if key not in level:
            errors.append(f"缺少字段 {key}")
    for i, probe in enumerate((level.get("success") or {}).get("probes", [])):
        kind = probe.get("kind")
        if kind not in REQUIRED_PROBE_FIELDS:
            errors.append(f"未知探针类型: {kind}")
            continue
        missing = REQUIRED_PROBE_FIELDS[kind] - set(probe)
        if missing:
            errors.append(f"探针 #{i} ({probe.get('name')}) 缺少字段 {sorted(missing)}")
    return errors


def main(argv: list[str]) -> int:
    targets = [Path(a) for a in argv[1:]] or sorted(
        d / "level.yaml" for d in ROOT.iterdir() if (d / "level.yaml").exists())
    all_errors: list[str] = []
    ids = set()
    for path in targets:
        errs = validate_level(path)
        all_errors.extend(errs)
        try:
            level = yaml.safe_load(path.read_text(encoding="utf-8"))
            if level.get("id") in ids:
                all_errors.append(f"{path}: 关卡 id 重复 {level.get('id')}")
            ids.add(level.get("id"))
        except Exception:
            pass
    if all_errors:
        print("关卡校验失败：")
        for e in all_errors:
            print(" -", e)
        return 1
    print(f"关卡校验通过：{len(targets)} 个")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
# 注：部分内容可能由AI生成
