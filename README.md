# NetOps Quest / 运维闯关

一个跑在浏览器里的运维闯关游戏。**每一关是一套真实运行、真实坏掉的网络环境**：真 DNS、真 TLS 证书、真 HTTP 服务、真反向代理。你用 `curl`、`openssl`、`dig` 这些真实工具去诊断、动手修；点「验证」时，判定器向实验环境发**真实 TCP/TLS/HTTP 请求**，按状态码、响应体、证书字段判过关。

没有选择题，没有关键词匹配，不看玩家打了什么字。

## 快速开始

**Windows 一键启动**：双击仓库根目录的 `start.bat`（或桌面的 `NetOpsQuest-Start.bat`）。
脚本会自动检查 64 位 Python 3.12、本地 `.venv` 与依赖，然后启动服务并打开浏览器；
玩游戏时保持窗口开着，按 `Ctrl+C` 停止。

命令行启动：

```bash
# Windows 11 / PowerShell，仓库根目录
python -m pip install -r requirements.txt
python -m game
```

也可以用一键脚本（会检查 Python 版本/位数，并优先安装预编译 wheel）：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_env.ps1   # Windows
bash scripts/setup_env.sh                                        # macOS / Linux
```

浏览器会自动打开 <http://127.0.0.1:8080>。选关 → 点「开始」→ 在终端里诊断 → 改配置 → reload → 点「验证」。

- **Docker Desktop 已启动**：走 Docker 实验网模式（独立 bridge 网络 + 实验 DNS + 工具容器，提供 01–05 关）。
- **没有 Docker**：自动回退到纯 Python 模式，全部 33 关都能玩（界面会标注「简化模式」）。
- 想强制走回退模式：`python -m game --no-docker`。

## Windows 安装报 cargo / MSVC / Failed to build wheel 怎么办

这类错误的根因通常不是"缺 Rust"，而是 **pip 没找到与当前 Python 匹配的预编译 wheel**，于是回退到源码编译（pydantic-core 需要 Rust，pyyaml 需要 C 编译器）。常见触发条件：

- 用了 **32 位 Python**（pydantic-core 等没有 32 位 wheel）；
- 用了 **太新的 Python**（如 3.14 预览版），依赖尚未发布对应 wheel；
- 依赖版本被**锁死**在某个小版本，恰好没有你当前 Python 的 wheel。

**推荐做法（不需要 Rust/MSVC）**：

1. 安装 **64 位 Python 3.12**（<https://www.python.org/downloads/windows/>）。
2. 删除旧 `.venv`，用 3.12 重建：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt --prefer-binary
```

3. 若想"缺 wheel 就立刻报清楚"而不是去编译，把 `--prefer-binary` 换成 `--only-binary=:all:`。

已经装了 Rust + MSVC 也可以继续用，但那属于"绕远路"：本项目的依赖在 64 位 Python 3.12 上都有官方 wheel，正常不需要编译器。

## 这是什么，不是什么

| 是 | 不是 |
|---|---|
| 真实 DNS/TLS/HTTP/反代，真实握手与证书校验 | 选择题、模拟器输出、假终端 |
| 判据来自判定器自己的探针请求 | 正则匹配玩家输入 |
| 一键 reset，状态确定可重复 | 改宿主 hosts / DNS / 防火墙 |
| 只监听 127.0.0.1，本机实验 | 公网服务、云账号、付费组件 |

## 三十三关

| 关卡 | 你要修什么 | 对应现实事故 |
|---|---|---|
| 01 一个 IP 两个站 | 默认站点吞掉未知 Host | 共享主机串站 |
| 02 DNS 轮询里的黑洞 IP | 多 A 记录里有一条不可达 | 多 A 记录局部故障，"时好时坏" |
| 03 SNI 选证书 | 443 上 SNI 路由配错证书 | 新域名证书映射漏配 |
| 04 证书少写了一个 SAN | 通配证书不覆盖多级子域 | 上线新子域全站红锁 |
| 05 反向代理上游挂了 | 分清 502 是上游挂了还是路由错 | 上游故障与路由误判 |
| 06 正向代理的 CONNECT 隧道 | 代理 ACL 为空，CONNECT 全被 403 | 企业代理漏配，新服务出不了网 |
| 07 端口被谁占了 | 遗留服务占着端口，edge 起不来 | 新服务上线 bind 失败 |
| 08 缓存与 TTL 的假象 | 记录改对了但 TTL 太长 | DNS 切换假象 |
| 09 504 还是 502 | 上游 2 秒，代理 1 秒就放弃 | 超时配置不当大量 504 |
| 10 429 与 retry-after | 限流太小，正常突发被 429 | 限流误伤 |
| 11 后缀匹配的 ACL 绕过 | 相似域名穿过代理白名单 | 访问控制绕过 |
| 12 Host 头能改掉重置链接 | 伪造 Host 窃取重置 token | 密码重置投毒 |
| 13 alias 少了斜杠 | ../ 读走站点根目录外的文件 | 目录穿越（nginx alias 配置错误类） |
| 14 反射 Origin 的 CORS | 任意站点读取用户数据 | CORS 配置错误 |
| 15 悬空的 CNAME | 记录指向已下线服务 | 子域接管 |
| 16 证书过期了 | 证书到期导致服务不可用 | 证书续期事故 |
| 17 同一个端口，两种命运 | 同端口下控制目标通、媒体目标被丢 | 目标级丢弃（校园网真实案例） |
| 18 换个出口就好了 | 校园网出口拦媒体，切蜂窝恢复 | 换出口恢复 + 保留证据 |
| 19 同一个目标，两个 AP 结果相反 | 两台策略设备配置不一致 | 策略按设备下发 |
| 20 幽灵 NS | NS 指向没有地址记录的名字 | 间歇性解析失败 |
| 21 区域传送必须拒绝 | AXFR 对任意客户端开放 | 内部资产清单泄露 |
| 22 Cookie 少了两个属性 | 缺 Secure / SameSite | 会话被窃取/跨站利用 |
| 23 握手成功，但一个字节都不回 | TLS 通、应用层零响应 | 僵尸端点骗过监控 |
| 24 修好你的抓包解析器 | TCP 重组基准算错 | 解析"成功"但结果为空 |
| 25 AI 网关没有鉴权 | 推理接口无 Key 即可调用 | AI 算力/数据被任意消费 |
| 26 AI Agent 改坏了配置 | 自动化变更对错混在一起 | 粗暴回滚扩大故障 |
| 27 MCP 服务把危险工具也暴露了 | 无鉴权 + exec 工具 | AI 工具链远程执行风险 |
| 28 抓取器能打内网（SSRF） | 无主机白名单 | AI 应用 SSRF |
| 29 订单导入的旧格式 | pickle 反序列化 RCE | 反序列化 RCE（与 CVE-2025-55182 同属反序列化类，协议不同） |
| 30 后台转账不需要确认 | CSRF + Cookie 无 SameSite | CSRF（跨站请求伪造） |
| 31 不需要签名也能当管理员 | JWT alg=none 绕过 | JWT alg=none 令牌伪造 |
| 32 登录框里的引号 | SQL 注入登录绕过 | SQL 注入（CVE-2023-34362 同类） |
| 33 诊断工具的目标参数 | 命令注入 RCE | 命令注入（CVE-2024-3400 同类） |

每关都有：3 级提示（最后一条给答案，扣星）、真实证据摘录、知识点卡片、可导出的 markdown 复盘。计分看提示次数与尝试次数（用时仅记录在证据里，不参与星级），三星评定。

29–33 关是**业务攻防关**：模拟商城、支付后台、云盘、CRM、网关五套业务，
HTTP 方法、请求头、Cookie、状态码全部真实。漏洞与修复由实验配置驱动，
判定器用真实请求验证攻击是否还被拦住。为避免把游戏进程变成靶机，
反序列化与命令执行采用确定性模拟，不会真的执行玩家提交的 payload。

## 验收自证

```bash
python scripts/verify_all.py          # 一键：证书 → 关卡校验 → 测试 → 冒烟
python -m pytest                      # 判定器双向用例 + reset 幂等 + 反文本判定约束
python levels/validate.py             # 关卡格式校验（33 关）
python scripts/dev_smoke_all.py       # 33 关：修复前必失败 → 修复后必通过
python scripts/demo/run_demo.py       # 自动演示 + 截图 + 复盘导出
python scripts/export_knowledge.py    # 导出结构化复盘与文档（RAG / few-shot 语料）
```

## 目录

```
start.bat          Windows 一键启动脚本
game/              控制面与引擎（FastAPI、判定器、实验后端、受限 shell）
levels/            33 个关卡，一关一个 level.yaml（含玩家初始文件）
labs/_images/      Docker 工具/判定镜像定义（模板由代码按需生成）
web/               浏览器界面（原生 HTML+JS+xterm.js，无构建链）
tests/             双向测试
docs/              架构、关卡格式、加关卡指南、学习者路线
scripts/           证书生成、模板生成、冒烟、演示与知识导出脚本
knowledge_export/  由关卡复盘与文档导出的结构化语料（RAG 切片 / 问答样本）
archives/          原始发布压缩包与扩展包安装说明（不纳入版本库）
```

## 设计边界（诚实说明）

- **仅推荐本机单人使用**：默认只监听 `127.0.0.1`，websocket 做 Origin 校验，非本机绑定需显式 `--allow-remote`；HTTP API 无认证、全局单会话。详见 [安全边界与部署说明](docs/SECURITY.md)。
- **受限 shell 不是安全沙箱**：它只做命令白名单和路径防手滑，不要在生产环境用。
- **回退模式是简化模式**：没有独立容器网络，DNS 需要用 `dig @127.0.0.1 -p 5353` / `curl --resolve` 指定，浏览器部分降级。界面上有明确标注。
- **两种后端覆盖全部关卡**：01–05 关有 Docker 模板，容器网络更接近真实拓扑；没有 Docker 时同样能用纯 Python 后端通关。
- **隔离浏览器**：用独立 user-data-dir + `--host-resolver-rules` 把实验域名映射到 127.0.0.1，不修改系统 hosts，也不需要管理员权限。
- 证书由游戏自带的私有 CA 签发，仅用于实验环境。

## 文档

- [知识手册](docs/KNOWLEDGE.md)
- [漏洞与真实事故对照](docs/VULNERABILITIES.md)
- [案例：校园网视频加载故障](docs/CASESTUDY.md)
- [AI 安全：四个新攻击面](docs/AI_SECURITY.md)
- [资产测绘方法论](docs/ASSESSMENT.md)
- [流量分析复盘](docs/TRAFFIC_ANALYSIS.md)
- [故障排查](docs/TROUBLESHOOTING.md)
- [架构](docs/ARCHITECTURE.md)
- [安全边界与部署说明](docs/SECURITY.md)
- [关卡格式](docs/LEVEL_FORMAT.md)
- [怎么加新关卡](docs/ADD_A_LEVEL.md)
- [学习者路线](docs/LEARNING_PATH.md)

## 许可证

MIT（见 [LICENSE](LICENSE)）。前端内置的 [xterm.js](https://xtermjs.org/) 依其 MIT 许可分发，声明见 `web/vendor/xterm/LICENSE`。
