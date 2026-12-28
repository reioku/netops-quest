"""实验网内探针执行器（在 judge 容器里运行，输出一行 JSON）。"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "/app")

from game.judge.prober import run_probe  # noqa: E402

if __name__ == "__main__":
    spec = json.loads(sys.argv[1])
    result = run_probe(spec, Path("/lab"))
    print(json.dumps(result, ensure_ascii=False))
# 注：部分内容可能由AI生成
