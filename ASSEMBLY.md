# 仓库说明

本仓库已经是完整单仓库，无需再组装：

```
game/      控制面与引擎
levels/    33 个关卡
labs/      Docker 镜像定义（模板由代码按需生成）
web/       浏览器界面
docs/      文档
scripts/   证书生成、冒烟、演示与知识导出脚本
```

Windows 直接双击 `start.bat` 启动；命令行执行 `python -m pip install -r requirements.txt` 后 `python -m game`。
私有 CA 与实验证书由 `python scripts/ensure_certs.py` 在本地生成，私钥不随仓库分发。

> 注：部分内容可能由AI生成
