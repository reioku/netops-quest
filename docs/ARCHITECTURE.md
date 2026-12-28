# 架构

## 一句话

控制面（FastAPI）负责会话与界面；实验面（Docker Compose 或纯 Python）提供**真实网络服务**；判定器用**自己的探针**向实验环境发真实请求。三者之间只有网络事实，没有"玩家答案"这种东西。

```
浏览器 (原生 JS + xterm.js)
  │  HTTP / WebSocket
  ▼
控制面 game/api.py ── 会话状态、workspace、提示、计分、导出
  │
  ├──► 判定器 game/judge/
  │      prober.py  socket + ssl + http.client + UDP DNS
  │      verdict.py 探针编排、证据日志、星级、复盘渲染
  │
  └──► 实验面 game/lab/
         backend.py        统一接口：start / stop / reload / exec
         edge.py           真实服务：vhost HTTP、SNI HTTPS、反代、权威 DNS、
                           正向代理(CONNECT)、限流、慢上游、遗留服务、
                           中间盒(按目标丢包)、客户端出口选择
         docker_templates.py  按需生成 Docker 模板（01–05 关）
         backend.py       Docker / 纯 Python 两种后端，同一接口
```

## 三条硬约束怎么落地

### 1. 判定必须来自真实请求

`game/judge/prober.py` 直接建 socket：

- **tcp**：`socket.create_connection`，看能否连上；
- **http**：手写请求行 + Host 头，`http.client.HTTPResponse` 解析；
- **https**：`ssl` 握手（可指定 SNI 与 CA），分别读取证书 CN/SAN/有效期、状态码、响应体；
- **dns**：手写 UDP DNS 查询报文，解析 A 记录应答。

探针结果结构化成 `checks`（期望 vs 实际），失败原因由**实际值**生成，例如"Host=unknown.lab 时服务端返回 200，期望 404"。`verify` 接口不接收任何请求体参数（有 AST 测试守着这条）。

### 2. 可重复

- 一局一个 workspace：`var/workspaces/<session>/`。
- reset = 删目录重建 + 重启实验服务；有幂等测试比对目录摘要。
- 证据日志 `evidence.jsonl` 追加写，reset 后从空开始。

### 3. 不碰宿主

- 所有服务只绑 `127.0.0.1`。
- Docker 模式：实验网是独立 bridge（10.66.0.0/24），DNS 是实验网内的 CoreDNS，玩家终端跑在 `tools` 容器里，宿主解析配置完全不参与。
- 回退模式：实验 DNS 在 127.0.0.1:5353，玩家用 `dig @127.0.0.1 -p 5353` / `curl --resolve` 访问——这本身就是第 2 关的教学点。
- 浏览器体验用独立 user-data-dir + `--host-resolver-rules`（进程级，不改系统 hosts）。

## 为什么这样选

| 决策 | 理由 | 代价 |
|---|---|---|
| 判定器用裸 socket/ssl 而不是 shell 出 curl | 需要精确控制"连哪个 IP + 报哪个 SNI + 发什么 Host"的组合 | 要自己解析 DNS 报文（已实现） |
| Docker 模板按需生成而不是提交一堆文件 | 少文件、可复现、改一处全生效 | 首次启动多几毫秒生成 |
| 前端原生 HTML+JS | 干净机器 clone 即跑，无 Node 构建链 | 没有组件复用，界面简单 |
| 回退模式与 Docker 模式共用一套关卡 YAML | 关卡数据只写一次 | 回退模式表达能力有限（无容器网络） |
| Docker 模式把模板复制进 workspace | 玩家改的是自己这份配置，reset 就是重新复制 | 首次要 build 两个小镜像 |

## 两种后端的差异

| | Docker 模式 | 纯 Python 回退 |
|---|---|---|
| 网络 | 独立 bridge + 实验 DNS + 黑洞 IP | 127.0.0.1 多端口 |
| 玩家终端 | tools 容器（curl/openssl/dig/tcpdump 齐全） | 宿主真实命令 + 游戏内工具（dnsquery/tlsprobe） |
| 第 2 关浏览器 | 直接访问 `app.lab` | 需 `--resolve`（简化） |
| 覆盖关卡 | 01–05 关（有模板的关卡） | 全部 33 关 |
| 标注 | — | 界面标注「简化模式」 |

## 状态与崩溃恢复

- 会话状态只在内存（当前关卡、workspace、提示/尝试计数）。重启游戏后重新点「开始」即可，workspace 会重建，结果确定。
- 每次验证都写 `evidence.jsonl`，复盘导出直接读最近一次结果。

## 关卡覆盖

| 关 | 机制 | 后端 |
|---|---|---|
| 01–05 | Host 分流 / DNS 黑洞 / SNI / SAN / 反代上游 | Docker 或 Python |
| 06–10 | CONNECT 隧道、端口占用、DNS TTL、代理超时、限流 | Docker 或 Python |
| 11–16 | ACL 绕过、Host 注入、路径穿越、CORS、悬空 CNAME、证书过期 | Docker 或 Python |
| 17–19 | 目标级丢弃（中间盒）、换出口、跨 AP 策略不一致 | Docker 或 Python |
| 20–28 | 幽灵 NS、AXFR、Cookie 属性、僵尸 TLS、PCAP 解析、AI 网关、变更审计、MCP 鉴权、SSRF 防护 | Docker 或 Python |
| 29–33 | 反序列化 RCE、CSRF、JWT alg=none、SQL 注入、命令注入 | Docker 或 Python |

## 已知限制 / TODO

- 多人、排行榜、关卡编辑器、录屏回放：不做（记在 README 的不做清单）。
- 受限 shell 只做白名单 + 路径防手滑，不是安全边界。
- 回退模式的浏览器体验弱于 Docker 模式，这是有意的降级。
