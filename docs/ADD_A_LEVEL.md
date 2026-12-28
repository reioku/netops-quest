# 怎么加新关卡

加关卡**不需要改引擎**。五步：

## 1. 建目录

```bash
mkdir -p levels/06-connect-tunnel/files
```

## 2. 写 level.yaml

从 `levels/_template.yaml`（或任意现有关卡）复制一份，改：

- `id` / `title` / `story`：一句话剧情；
- `topology.nodes`：只影响界面展示；
- `faults`：初始注入的故障，界面会列出来；
- `success.probes`：**修好之后**网络应该呈现的事实（这是唯一的通关依据）；
- `hints`：必须 3 条，最后一条给答案；
- `debrief`：知识点、复盘问题、现实事故类型。

探针字段见 [LEVEL_FORMAT.md](LEVEL_FORMAT.md)。常用组合：

```yaml
# 同一个 IP 上两个域名，靠 Host 分流
- { name: a-by-host, kind: http, host: a.lab, port: 8086, expect_status: 200, expect_body: "A" }

# TLS：必须用对的 SNI 拿到对的证书
- { name: a-tls, kind: https, host: a.lab, sni: a.lab, port: 8446,
    ca: certs/lab-ca.pem, expect_tls_verify: true, expect_cert_cn: a.lab }

# 上游真的挂了（连接被拒绝/超时）
- { name: upstream-down, kind: tcp, connect_ip: 127.0.0.1, port: 8099, expect_connect_fail: true }
```

## 3. 准备玩家 workspace 的初始内容

`files/` 会被整份复制进玩家的 workspace。至少包含：

- `lab.yaml`：回退模式的实验配置（把故障写在这里）；
- `sites/<name>/index.html`：站点内容（body 里的标记要和探针 `expect_body` 对得上）。

需要证书就复用 `certs/`（仓库自带私有 CA 与 alpha/beta/wildcard 三张证书），或在关卡里让玩家自己 `issue-cert`。

## 4. 需要容器网络就加 Docker 模板

`labs/<id>/template/` 会被复制进 workspace，结构参考现有关卡：

```
template/
├── docker-compose.yml   # 服务、端口、网络（10.66.0.0/24）
├── nginx/nginx.conf     # 初始故障配置
├── dns/Corefile         # 需要实验 DNS 时
└── backup/nginx.conf    # 需要上游时
```

只能从实验网内访问的目标（黑洞 IP、CoreDNS），在探针上加 `docker: { in_lab: true, ... }` 覆盖。

## 5. 验证

```bash
python levels/validate.py levels/06-connect-tunnel
python -m pytest tests/test_levels.py
```

再补两个测试（照抄 `tests/test_judge.py` 的写法）：

```python
def test_level6_fix_passes_and_break_fails(backend):
    level, ws = _ws("06-connect-tunnel", "t6")
    backend.start(level, ws)
    try:
        assert judge_level(level, ws, "python")["passed"] is False   # 修复前必失败
        apply_fix(ws)
        backend.reload(ws)
        assert judge_level(level, ws, "python")["passed"] is True    # 修复后必通过
    finally:
        backend.stop()
```

## 检查清单

- [ ] `python levels/validate.py` 通过
- [ ] 修复前判定为失败（否则关卡等于白送）
- [ ] 修复后判定为通过
- [ ] 故意改坏 → 失败；改回 → 通过
- [ ] 没有新增任何"看玩家回答"的判据
- [ ] 不监听公网、不改宿主配置
- [ ] 故事、提示、复盘问题写人话，像资深同事在 pair review

> 注：部分内容可能由AI生成
