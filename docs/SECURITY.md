# 安全边界与部署说明

本项目是**本机单机学习实验环境**，不是面向不可信用户的在线靶场。请按下面的边界使用。

## 已实施的保护

| 保护 | 位置 | 效果 |
|---|---|---|
| 默认仅监听本机 | `game/__main__.py` (`--host 127.0.0.1`) | 局域网主机默认无法访问 |
| 非本机绑定需显式放行 | `game/__main__.py` (`--allow-remote`) | `--host 0.0.0.0` 会直接退出并提示风险；加 `--allow-remote` 才启动并打印警告 |
| WebSocket Origin 校验 | `game/api.py` (`/ws/terminal`) | 非本机页面的跨站 WebSocket 升级在握手前以 `1008` 拒绝；无 Origin 的本地脚本客户端不受影响 |
| HTTP Host 白名单 | `game/api.py` (`_local_host_guard`) | 拒绝 DNS rebinding 等伪造 Host 头的请求（只允许 `127.0.0.1`/`localhost`/`::1`）；显式 `--allow-remote` 时放行 |
| 前端统一 HTML 转义 | `web/app.js` (`escapeHtml`) | 简报、拓扑、提示、探针名称与失败原因全部转义，避免响应体片段触发同源 XSS |
| 工作区路径防护 | `game/state.py` (`_safe_target`) | 拒绝绝对路径、`..` 穿越和指向工作区外的符号链接；用于关卡初始文件写入、文件读写接口 |
| 终端白名单与脚本路径校验 | `game/shell.py` | `python` 只运行 workspace 内 `.py`，禁止 `-c`/`-m`；`issue-cert --out` 与文件接口共用 `_safe_target` 防越界；`curl` 拦截 `-o<path>`/`--output=<path>` 等合并写法及 `file://` 读取并做 workspace 包含校验 |
| 外部端口冲突预检 | `game/lab/backend.py` | 若「期望不可达」的探测目标已被宿主程序监听，直接报明确端口冲突，避免关卡无解 |
| 持续集成 | `.github/workflows/ci.yml` | Ubuntu + Windows 矩阵：关卡校验、pytest 与 33 关双向冒烟 |

## 明确存在、尚未消除的风险

1. **HTTP API 没有认证与授权**。任何能访问监听地址的人都可以调用 `/api/session/start`、`/api/session/reset`、`/api/session/verify` 和文件接口。
2. **全局单会话模型**。`game/api.py` 使用模块级 `SESSION`，多个浏览器共享同一关、工作区和终端；不是多租户隔离。
3. **受限 Shell 不是安全沙箱**。白名单只防手滑；纯 Python 回退模式下 `python <workspace 脚本>` 用宿主 Python 解释器执行，继承当前用户的文件、进程与网络权限。
4. **Docker 模式也不是强隔离**。当前 compose 模板（`game/lab/docker_templates.py`）未使用 `privileged`、未挂载 `docker.sock`、静态配置只读挂载、独立 bridge 网络；但 `tools` 容器把整个工作区以读写方式挂载到 `/lab`，且镜像以默认用户运行。容器资源配额（CPU/内存/PID）、出站网络限制与 seccomp/AppArmor 策略尚未配置。
5. **镜像与依赖可重复性**。本地镜像标签为 `netops-quest-{tools,judge}:latest`；基础镜像部分固定版本（如 `nginx:1.27-alpine`、`coredns/coredns:1.11.3`），依赖使用范围约束而非锁文件。
6. **模拟与真实行为的区别**。29–33 关的反序列化与命令执行为确定性模拟，不会真的执行玩家提交的 payload；纯 Python 回退模式没有独立容器网络，DNS/TLS 行为与 Docker 模式不同。
7. **关卡答案在前端可见**。`GET /api/levels` 与 `/api/session/status` 会返回完整关卡对象（含第 3 条「答案：」提示与初始文件）。这是单人学习游戏的防作弊取舍：若隐藏需同时调整 `web/app.js` 的提示展示逻辑，本次未改前端。
8. **服务端无一次性会话 token**。虽然已校验 Origin 与 Host，但 HTTP API 仍无 CSRF token；如要面向不可信网络部署，需补齐认证与 token。

## 部署建议

- **推荐**：普通用户权限 + 默认 `127.0.0.1` 绑定 + 本地浏览器打开；不要以管理员身份运行。
- **禁止**：在公网或无认证反向代理后直接暴露；向不可信用户提供宿主机 Python 回退终端。
- 若确需在可信局域网演示，需先补齐认证、会话隔离、资源限额与容器加固，再显式使用 `--allow-remote`。

## 后续整改 backlog

- **P0（开放前必须）**：HTTP/WebSocket 认证与会话隔离；每个会话独立工作区与终端；容器用户/能力/资源配额审计。
- **P1**：CPU/内存/进程数/文件大小/请求频率/执行时长限制；依赖锁文件与镜像摘要；并发、符号链接与异常恢复测试。
- **P2**：扩展 TCP/IPv6/路由与二层实验；逐关标注「真实服务 / 简化模拟 / 确定性漏洞模拟」。

> 本文件对应静态审查报告的 P0/P1/P2 条目，结论以当前仓库源码为准；正式安全评估仍需动态测试与具体 commit SHA。
