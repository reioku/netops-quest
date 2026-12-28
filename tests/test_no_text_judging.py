"""反向约束：判定路径不得出现任何"看玩家回答文本"的逻辑。

做法：静态扫描判定器与验证接口源码，禁止引用玩家提交内容/答案字段，
并确认关卡格式里没有 answer 之类的字段。
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN = re.compile(
    r"player_answer|user_answer|answer_text|submitted_text|"
    r"request\.(body|json)\(\)|\.answer\b", re.IGNORECASE)


def test_judge_sources_do_not_read_player_text():
    for path in (ROOT / "game" / "judge").glob("*.py"):
        src = path.read_text(encoding="utf-8")
        assert not FORBIDDEN.search(src), f"{path.name} 疑似读取玩家输入"


def test_verify_endpoint_takes_no_answer_payload():
    """verify 接口不接收任何请求体参数：判据只能来自探针。"""
    import ast

    tree = ast.parse((ROOT / "game" / "api.py").read_text(encoding="utf-8"))
    fn = next(n for n in ast.walk(tree)
              if isinstance(n, ast.FunctionDef) and n.name == "verify")
    assert not fn.args.args, "verify 不应接收玩家提交的任何参数"
    assert not fn.args.kwonlyargs


def test_level_format_has_no_answer_field():
    """关卡里可以有 expect_answers（探针期望值），但不得有"玩家答案"字段。"""
    import yaml

    def keys(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                yield str(k).lower()
                yield from keys(v)
        elif isinstance(obj, list):
            for item in obj:
                yield from keys(item)

    forbidden = {"answer", "answers", "player_answer", "answer_text", "submitted_text"}
    for lv_dir in (ROOT / "levels").iterdir():
        p = lv_dir / "level.yaml"
        if not p.exists():
            continue
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
        assert not forbidden & set(keys(data)), p


def test_probes_are_all_network_kinds():
    from game import state

    for lv in state.list_levels():
        for probe in lv["success"]["probes"]:
            assert probe["kind"] in {"tcp", "http", "https", "dns", "connect", "script"}, (lv["id"], probe)
# 注：部分内容可能由AI生成
