# 知识手册

这份手册把三十三关里遇到的机制串成一条线。每一节都给出「怎么亲眼看到它」的命令。

## 1. DNS：名字是怎么变成地址的

### 解析路径

```
应用 → 系统解析器 → 本地缓存 → hosts → 递归 DNS → 权威 DNS
```

- **hosts 优先级最高**：改 hosts 能立刻覆盖解析，但只影响本机。
- **缓存按 TTL 计算**：记录改了，缓存里可能还是旧值。
- **多条 A 记录 = 客户端自己挑**：没有健康检查，一条坏记录就会造成随机失败。

### 怎么看

```bash
dig @127.0.0.1 -p 5353 app.lab A          # 直接问权威，绕过缓存
dig @127.0.0.1 -p 5353 app.lab A +noall +answer   # 只看应答
curl --resolve app.lab:18082:127.0.0.1 http://app.lab:18082/   # 手动指定 IP
```

`--resolve` 的格式是 `域名:端口:IP`，可以写多条。它跳过 DNS，但**不改变 Host 头**。

### 常见误区

- 「改了 DNS 就生效」——错，还要等 TTL 过期。
- 「多条 A 记录是负载均衡」——不是，它只是轮询，坏节点照样被分到流量。

## 2. IP 是在哪，域名是谁

同一个 IP 可以承载成千上万个站点，靠两件事区分身份：

| 层 | 携带的名字 | 加密了吗 | 谁能看到 |
|---|---|---|---|
| TLS ClientHello 的 **SNI** | `server_name` | 明文 | 链路上所有人 |
| HTTP 的 **Host** 头 | `Host:` | 加密后 | 只有两端 |

所以：

- 证书按 **SNI** 选（握手阶段还没解密，只能看 SNI）。
- 虚拟主机按 **Host** 选（应用层，已经解密）。
- 两者可以不一致：SNI 报 A、Host 报 B，证书校验按 A，站点路由按 B——这正是很多"串站"问题的根源。
- 直接用 IP 访问时没有域名，证书校验和虚拟主机都会失效，很多服务（比如 Cloudflare）会直接拒绝（1003）。

```bash
openssl s_client -connect 127.0.0.1:8443 -servername alpha.lab -CAfile certs/lab-ca.pem
curl -v -H 'Host: beta.lab' http://127.0.0.1:8081/
```

## 3. TLS 证书校验到底在校验什么

三件事，缺一不可：

1. **链可信**：证书能追到一个你信任的 CA（`ERR_CERT_AUTHORITY_INVALID`）。
2. **没过期**：`notBefore` / `notAfter`（`ERR_CERT_DATE_INVALID`）。
3. **名字匹配**：主机名必须出现在 **SAN** 里（`ERR_CERT_COMMON_NAME_INVALID`）。CN 已经不再是浏览器的主要依据。

### 通配符的边界

`*.lab.local` 只匹配**一层**标签：

- `api.lab.local` ✅
- `api.sub.lab.local` ❌（两级）

### 自签 vs 私有 CA

- 自签证书：自己给自己签名，浏览器默认不信任，一定报错。
- 私有 CA：游戏里的 `certs/lab-ca.pem`。客户端显式信任它之后，链是可信的，此时如果还报错，就一定是**名字不匹配**或**过期**——这让排错变得可区分。

```bash
openssl x509 -in certs/wildcard.pem -noout -text | grep -A1 "Subject Alternative Name"
```

## 4. 代理：正向与反向

| | 正向代理 | 反向代理 |
|---|---|---|
| 代表谁 | 客户端 | 服务端 |
| 典型协议 | HTTP `CONNECT` 隧道 | `proxy_pass` / upstream |
| 客户端知道目标吗 | 知道（自己发起 CONNECT） | 不知道（只看到代理） |
| 常见故障 | ACL 拒绝 403、DNS 解析不了 | 502/504、路由配错 |

### CONNECT 隧道

```
客户端 → 代理: CONNECT backend.lab:8087 HTTP/1.1
代理 → 客户端: HTTP/1.1 200 Connection Established
（之后代理只搬字节，不再解析内容）
```

ACL 按 **CONNECT 的目标主机** 放行，空 ACL 等于全拒。

## 5. 怎么读一份真实 HTTP 响应

```http
HTTP/1.1 429 Too Many Requests
Retry-After: 12
x-reject-reason: rate-limit
x-request-id: req-1735242123000
Content-Type: application/json

{"error":"rate limited"}
```

- **状态码**决定下一步动作：
  - `2xx` 成功；`301/302` 去别处拿；`304` 用缓存。
  - `400/401/403/404` 是客户端这边的问题，重试通常没用。
  - `429` 是**临时**限流，按 `Retry-After` 退避重试。
  - `402` 是计费/配额语义，和 429 不是一回事。
  - `502` 上游连不上或回错；`504` 上游连上了但等不及；`503` 服务暂时不可用。
- **`x-request-id`**：拿它去查服务端日志，能精确定位这一次请求。
- **`Retry-After`**：秒数，或者一个 HTTP 日期。

## 6. 排错顺序（通用套路）

1. **先确认服务在监听**：端口对不对、有没有被占用（bind 失败是启动期错误，不是 5xx）。
2. **再看 DNS**：解析到哪个 IP、TTL 多少、有没有多条记录。
3. **再手动指定 IP 打一次**（`--resolve`）：区分"解析问题"和"服务问题"。
4. **再看 TLS**：SNI 对不对、证书 SAN 覆盖不覆盖、CA 信任不信任。
5. **最后看应用层**：Host 对不对、状态码是什么、响应头给了什么线索。

## 7. 常用命令速查

```bash
# DNS
dig @127.0.0.1 -p 5353 app.lab A +short
nslookup -port=5353 app.lab 127.0.0.1

# TLS
openssl s_client -connect 127.0.0.1:8443 -servername beta.lab -CAfile certs/lab-ca.pem
openssl x509 -in certs/beta.pem -noout -subject -dates -ext subjectAltName

# HTTP
curl -v -H 'Host: api.lab' http://127.0.0.1:8085/
curl --resolve app.lab:18082:127.0.0.1 http://app.lab:18082/
curl -s -o /dev/null -w '%{http_code} %{time_total}\n' http://127.0.0.1:8093/

# 端口
ss -ltnp            # Linux
netstat -ano | findstr :8088   # Windows
```

## 8. 目标级丢弃：ping 通但 TCP 死

这是最容易被误判的一类故障：

- `ping` 通（ICMP 不受策略影响），但特定目标的 TCP 握手 0 成功。
- 同一个端口上，控制目标 100% 可达，媒体/业务目标 0 握手。
- SYN 退避数十秒后才收到单发 RST —— 中间盒/策略设备的典型指纹。

排错要点：**同端口跨目标对照**，而不是按端口聚合统计（辛普森悖论）。完整案例见 [CASESTUDY.md](CASESTUDY.md)。

## 9. 游戏内工具（回退模式）

Windows 上可能没有 `dig` / `openssl`，游戏提供了等价的**真实**工具：

| 命令 | 作用 | 对应真实工具 |
|---|---|---|
| `dnsquery <name> [--server] [--port]` | 真实 UDP DNS 查询，显示 IP 和 TTL | `dig` |
| `tlsprobe <host:port> [--sni] [--ca]` | 真实 TLS 握手，显示证书 CN/SAN/有效期 | `openssl s_client` |
| `issue-cert --cn ... --san ... --out ...` | 用实验 CA 重签证书 | `openssl x509 -req` |
| `reload` | 重载实验配置 | `nginx -s reload` |

> 注：部分内容可能由AI生成
