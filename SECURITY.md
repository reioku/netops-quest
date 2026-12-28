# 安全策略

本项目是**本机单机学习实验环境**，默认仅监听 `127.0.0.1`，不是面向不可信用户的在线靶场。

## 安全边界

完整的已实施保护、已知残余风险与部署建议见 [docs/SECURITY.md](docs/SECURITY.md)。

简要说明：

- 默认绑定本机，并校验 HTTP `Host` 与 WebSocket `Origin`，抵御 DNS rebinding 与跨站 WebSocket；
- 工作区文件读写、终端写文件参数均做路径包含校验，受限 Shell 不是安全沙箱；
- 前端对用户可控文本与探针失败原因统一 HTML 转义；
- 服务**没有认证与会话隔离**，请勿暴露到公网或不可信网络；确需局域网演示须显式 `--allow-remote` 且自行承担风险。

## 报告漏洞

如发现安全问题，请优先通过 GitHub 私密渠道（Security Advisories / 私有 Issue）报告，或在 [Issues](https://github.com/reioku/netops-quest/issues) 中先说明"安全问题"并避免公开可武器化细节。

请附带：

- 复现步骤与影响范围（本机默认配置 vs `--allow-remote` / Docker 模式）；
- 涉及文件与行号、Python / 系统版本；
- 建议的修复方向（可选）。

维护者会先确认边界与复现，再决定公开披露与修复版本。

## 内容来源声明

仓库中部分教学文本与代码由 AI 辅助生成，已在各文件中标注；`web/vendor/` 下的第三方文件保持上游原样并附原始许可证。
