# 组装说明

三个包按相对路径合并到同一个目录即可得到完整仓库：

```
netops-quest-core/    引擎、界面、测试、脚本
netops-quest-levels/  33 个关卡、Docker 镜像定义、实验证书
netops-quest-docs/    文档与演示截图
```

组装后：

```bash
python -m pip install -r requirements.txt
python scripts/verify_all.py     # 一键自检
python -m game
```

注意：`levels/`、`labs/`、`certs/` 必须和 `game/`、`web/` 在同一层。
证书由 `python scripts/ensure_certs.py` 在本地生成，私钥不随发布包分发。

> 注：部分内容可能由AI生成
