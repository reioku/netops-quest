# 故障排查（游戏本身）

## 启动不了

**`python -m game` 报 `ModuleNotFoundError`**
依赖没装。在仓库根目录执行：

```bash
python -m pip install -r requirements.txt
```

**端口 8080 被占用**
换一个端口：`python -m game --port 8081`。

**浏览器没自动打开**
手动访问 <http://127.0.0.1:8080>，或用 `--no-browser` 关掉自动打开。

## Docker 相关

**界面上显示「Docker 不可用」**
这是正常的回退模式，不影响通关。想用 Docker 模式：启动 Docker Desktop，确认 `docker info` 能跑通，再点「开始」。

**`docker compose up` 失败**
常见原因：

- 端口被占用：`8081/18082/8083/8084/8085/8443/8444/5353/5354/5355` 中某个被别的程序占了。关掉占用进程，或改 `game/lab/docker_templates.py` 里的端口映射。
- 首次构建镜像需要联网（`pip install cryptography`、`apk add`）。网络受限时会失败，此时回退模式仍可玩。
- Windows 上 Docker Desktop 未启动或 WSL2 后端异常。

**只有 01–05 关有 Docker 模式？**
是的。06–33 关自动使用纯 Python 回退模式，这是有意的：进阶关的机制（CONNECT 隧道、限流、超时）在回退模式里表达得更直接。

## 实验环境相关

**点「开始」后判定一直是失败，但我觉得我改对了**
按顺序检查：

1. 改完配置有没有点「保存」再点「reload」？只保存不 reload 不生效。
2. reload 的输出里有没有「监听失败」之类的错误？
3. 有没有别的进程占着实验端口？
4. 点「重置环境」回到干净状态，重新做一遍。

**第 7 关 reload 提示端口被占用**
这就是本关的故障本身，不是 bug。按提示改端口。

**第 2 关 `curl app.lab` 解析不了**
回退模式不改宿主 DNS，所以要用 `--resolve` 或 `dig @127.0.0.1 -p 5353`。Docker 模式下实验网内可以直接解析。

**浏览器里打不开实验域名**
点「在隔离浏览器打开」会启动一个独立配置的 Edge/Chrome，并用 `--host-resolver-rules` 把实验域名映射到 127.0.0.1。注意：

- URL 里要带端口，例如 `http://alpha.lab:8081/`。
- 如果 Edge 不在 PATH 里，Windows 上会启动失败；可以改用 Chrome，或直接用 curl。
- Linux 的 `xdg-open` 不支持 host-resolver-rules，浏览器体验会降级。

**终端里提示「命令不在白名单」**
受限 shell 只允许 `curl / dig / nslookup / openssl / ping / tcpdump` 和游戏内工具；`python` 只能运行 workspace 里的 `.py` 脚本（不支持 `-c`/`-m`）。这是防手滑，不是安全沙箱。

**Windows 上没有 dig / openssl**
用游戏内工具：`dnsquery`、`tlsprobe`、`issue-cert`。它们做的是真实的网络请求/密码学操作，不是模拟输出。

## 判定相关

**判定通过/失败和我预期相反**
判定器只看网络事实。打开结果里的「查看真实证据」，对照请求行、状态行、证书字段、DNS 应答，就能看出差异在哪。判据里没有任何"看玩家回答"的逻辑（有测试守着）。

**想确认判定不是假通过**
```bash
python -m pytest                      # 双向用例：修复前必失败、修复后必通过
python scripts/dev_smoke_all.py       # 三十三关冒烟
```

## 其他

**证书过期了**
实验证书有效期 825 天。重新生成：

```bash
python scripts/gen_certs.py --force
```

**想彻底清空状态**
删除 `var/` 目录即可（workspaces、模板、证据都在里面）。

**重启后状态**
会话状态只在内存里；重启后重新点「开始」，workspace 会重建，结果确定。


## 安装依赖时报 cargo / MSVC / Failed to build wheel

根因通常是 pip 没找到当前 Python 对应的预编译 wheel，回退到源码编译。处理顺序：

1. 确认是 **64 位 Python 3.12**（32 位或过新版本都没有 wheel）。
2. 删除旧 `.venv`，用 `py -3.12 -m venv .venv` 重建。
3. 安装时加 `--prefer-binary`；想缺 wheel 就立刻报清楚，用 `--only-binary=:all:`。
4. 不需要安装 Rust 或 MSVC——那只是源码编译的兜底路径。

一键脚本：`powershell -ExecutionPolicy Bypass -File scripts\setup_env.ps1`。

> 注：部分内容可能由AI生成
