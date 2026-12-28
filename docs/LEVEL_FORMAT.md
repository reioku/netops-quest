# 关卡格式

一关 = **一个文件**：`levels/<id>/level.yaml`。玩家 workspace 的初始内容用 `workspace` 内联声明，不再需要额外目录。

```
levels/01-host-vhost/
└── level.yaml      # 关卡声明 + 玩家初始文件（本文档）
```

`level.yaml` 的完整 schema 在 `levels/schema.json`，校验命令：

```bash
python levels/validate.py
```

## 字段说明

```yaml
id: 01-host-vhost            # 唯一，两位序号 + 短横线名
title: 一个 IP，两个站
story: >                     # 剧情，一屏能读完
  ...
topology:
  summary: 一台 nginx，一个 127.0.0.1:8081
  nodes:                     # 只用于界面展示
    - { id: edge, label: "nginx (HTTP :8081)", ip: "127.0.0.1:8081" }

services:                    # Docker 模式的服务声明（示意，实际模板在 labs/）
  - { name: edge, image: "nginx:1.27-alpine", ports: ["127.0.0.1:8081:80"] }

faults:                      # 初始注入的故障，界面上展示
  - { id: default-swallow, desc: "未知 Host 被默认站点吞掉" }

success:                     # 程序化通关判据：全部探针通过 = 过关
  probes:
    - name: alpha-by-host
      kind: http             # tcp | http | https | dns | connect | script
      host: alpha.lab        # 请求头里的 Host
      port: 8081
      connect_ip: 127.0.0.1  # 省略时默认 127.0.0.1
      sni: alpha.lab         # https 用：TLS ClientHello 的 server_name
      path: /
      timeout: 3
      expect_status: 200
      expect_body: "ALPHA"
      expect_tls_verify: true
      ca: certs/lab-ca.pem   # 相对 workspace
      expect_cert_cn: alpha.lab
      expect_cert_san: alpha.lab
      expect_connect_fail: true   # tcp 用：期望连不上
      expect_answers: ["127.0.0.1"]  # dns 用：期望的 A 记录集合
      expect_answer_count: 1
      docker: { connect_ip: "10.66.0.250", port: 80, in_lab: true }  # Docker 模式覆盖

hints:                       # 必须恰好 3 条，最后一条可直接给答案
  - "..."
  - "..."
  - "..."

debrief:
  concepts: ["..."]          # 知识点卡片
  questions: ["..."]         # 复盘问题
  incident: "..."            # 对应现实哪类事故

workspace:                   # 玩家 workspace 的初始文件（相对路径 → 内容）
  lab.yaml: |
    edge:
      http:
        listen: "127.0.0.1:8081"
        ...
  sites/alpha/index.html: |
    <!doctype html><html><body><h1>ALPHA</h1></body></html>
```

## 探针种类与必填项

| kind | 必填 | 可选判据 |
|---|---|---|
| `tcp` | `port`、`expect_connect_fail` | — |
| `http` | `host`、`port` | `expect_status`、`expect_body`、`path`、`connect_ip`、`repeat` |
| `https` | `host`、`port`、`sni` | `expect_tls_verify`、`ca`、`expect_cert_cn`、`expect_cert_san`、`expect_status`、`expect_body` |
| `dns` | `host`、`port` | `expect_answers`、`expect_answer_count`、`expect_ttl_max` |
| `connect` | `target`、`port` | `expect_status`、`expect_body`（代理返回 200 建隧道后，在隧道里发 HTTP） |
| `script` | `run` | 在 workspace 内执行指定脚本，按输出/副作用判定 |

`repeat` 用于验证限流/突发行为：连续请求 N 次，**全部**满足 `expect_status` 才算通过。
`expect_ttl_max` 用于验证 DNS 缓存行为：记录改对了但 TTL 太长，仍然判失败。

## Docker 模式覆盖（`docker` 块）

有些目标只能从实验网内访问（黑洞 IP、CoreDNS 本身）。`docker` 块里的字段会在 Docker 后端下覆盖探针：

```yaml
- name: blackhole-really-unreachable
  kind: tcp
  connect_ip: 127.0.0.2       # 回退模式
  port: 18082
  expect_connect_fail: true
  docker: { connect_ip: "10.66.0.250", port: 80, in_lab: true }
```

`in_lab: true` 表示这条探针在 `judge` 容器里执行（`docker compose exec judge python /app/game/judge/runner.py '<json>'`），而不是从宿主发。

## 玩家可编辑的实验配置（回退模式）

回退模式读 workspace 里的 `lab.yaml`，结构：

```yaml
dns:
  listen: "127.0.0.1:5353"
  records: { app.lab: ["127.0.0.1", "127.0.0.2"] }

edge:
  http:
    listen: "127.0.0.1:8081"
    vhosts:
      alpha: { server_names: [alpha.lab], root: sites/alpha }
      beta:  { server_names: [beta.lab],  root: sites/beta }
    default_vhost: alpha      # null = 未知 Host 返回 404
  https:
    listen: "127.0.0.1:8443"
    sni:
      alpha.lab: { cert: certs/alpha.pem, key: certs/alpha-key.pem }

upstreams:                    # 反向代理用
  primary: { listen: "127.0.0.1:8090" }                 # 无 root = 死端口
  backup:  { listen: "127.0.0.1:8091", root: sites/backup }

forward_proxy:                # 正向代理（CONNECT 隧道）
  listen: "127.0.0.1:8086"
  allow_connect: [backend.lab]     # ACL：允许 CONNECT 的目标主机

extra_services:               # 遗留服务（用来制造端口占用）
  - { name: legacy, listen: "127.0.0.1:8088", root: sites/legacy }
```

vhost 还支持：

```yaml
rate_limit: { limit: 100, per_seconds: 60 }   # 固定窗口限流，超限返回 429 + Retry-After
delay: 2                                       # 响应前延迟（模拟慢上游）
password_reset: true                           # 提供 /reset 演示页
canonical_host: app.lab                        # 生成绝对链接时使用的固定域名
unsafe_path_join: true                         # 故障开关：不做路径规范化（路径穿越）
cors: { reflect_origin: true, allow_credentials: true }   # 故障开关：反射 Origin
cors: { allow_origins: [https://app.lab], allow_credentials: false }  # 正确配置
```

`forward_proxy.match` 取 `exact`（正确）或 `suffix`（故障：后缀匹配可被相似域名绕过）。
`forward_proxies` 是多出口写法（键名即出口名），每项支持 `blocked_hosts`。

中间盒与客户端（17–19 关）：

```yaml
firewall:                       # 单台策略设备
  listen: "127.0.0.1:8105"
  upstream: "127.0.0.1:8106"
  blocked: ["bad.cdn.lab"]      # 按 Host/SNI 匹配
  match: exact                  # 或 suffix（故障）
  mode: drop                    # drop = 静默丢弃；reset = 关闭连接

firewalls:                      # 多台策略设备（按入口分别配置）
  ap1: { listen: "127.0.0.1:8119", upstream: "127.0.0.1:8121", blocked: ["bad.cdn.lab"] }
  ap2: { listen: "127.0.0.1:8120", upstream: "127.0.0.1:8121", blocked: ["bad.cdn.lab"] }

client:                         # 客户端出口选择（/fetch 返回真实抓取结果）
  listen: "127.0.0.1:8118"
  egress: campus                # campus | cellular
  proxies: { campus: "127.0.0.1:8116", cellular: "127.0.0.1:8117" }
  target: "http://media.cdn.lab:8115/"
```

`expect_no_response: true` 用于断言"目标完全没有回 HTTP 响应"（目标级丢弃的指纹）。

DNS 与安全类配置：

```yaml
dns:
  axfr_allowed: false          # true = 故障：区域传送对所有人开放
  records:
    lab: { ns: ["dns1.lab", "dns2.lab"] }   # NS 委派
    dns2.lab: ["127.0.0.1"]                  # 缺这一条 = 幽灵 NS

edge:
  http:
    vhosts:
      app:
        cookie: { name: JSESSIONID, secure: true, same_site: Lax }
        headers: { Strict-Transport-Security: "max-age=31536000" }
  https:
    vhosts:
      app: { server_names: [app.lab], zombie: true }   # zombie = 只握手不响应
```

对应探针：`qtype: 2`（NS）、`expect_ns_names`、`expect_axfr: refused`、`expect_header_contains`。

AI 安全类服务：

```yaml
edge:
  http:
    vhosts:
      gateway:
        server_names: [ai.lab]
        ai_gateway: { auth_required: true, api_keys: ["sk-lab-123"], model: "lab-1" }
      mcp:
        server_names: [mcp.lab]
        mcp: { auth_required: true, token: "mcp-lab-token", tools: ["read_status"] }
      fetch:
        server_names: [fetch.lab]
        fetcher: { allowed_hosts: ["localhost"] }     # SSRF 允许列表
```

对应探针：`method: POST`、`body: '{...}'`、`expect_json: {...}`（响应 JSON 字段子集）。

`script` 探针用于"修工具"类关卡：按 `run` 依次执行命令，取输出里最后一行 JSON，与 `expect_json` 做字段子集比对。命令来自关卡文件（不是玩家输入），工作目录是玩家 workspace。

安全类探针断言：

```yaml
expect_body_not_contains: ["evil.lab"]        # 响应体不得包含这些片段
expect_header_not:                            # 响应头不得等于这些值
  access-control-allow-origin: ["*", "https://evil.com"]
expect_proxy_status: 403                      # connect 探针：期望代理拒绝
headers: { Origin: "https://evil.com" }       # 探针额外请求头
```

`edge.http.proxy_timeout` 控制反向代理等待上游的秒数（超时返回 504）。

Docker 模式下玩家编辑的是 `docker-compose.yml`、`nginx/nginx.conf`、`dns/Corefile`，改完执行 `reload`（控制面会向 nginx 发 `nginx -s reload`）。

## 设计约束

- **判据里不允许出现任何"玩家回答"字段**。有测试静态扫描关卡 YAML 与判定器源码。
- 探针只描述"修好之后网络应该是什么样"，不描述"玩家应该做什么"。
- 每关必须能被"故意改坏 → 判定失败；改回 → 通过"双向验证。

> 注：部分内容可能由AI生成
