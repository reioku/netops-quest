# 怎么加新关卡

加关卡**不需要改引擎**。五步：

## 1. 建关卡目录

```bash
mkdir -p levels/06-connect-tunnel
```

每关只有一个 `level.yaml`；玩家的初始文件直接内联在 `workspace` 字段里，不再使用 `files/` 目录。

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

## 3. 在 `level.yaml` 中内联 workspace 初始文件

`workspace` 是一个「相对路径 → 文件内容」的映射，启动时逐项写进玩家的 workspace：

```yaml
workspace:
  lab.yaml: |
    edge:
      http:
        listen: "127.0.0.1:8086"
        vhosts: { ... }
  sites/alpha/index.html: "ALPHA\n"
```

至少包含 `lab.yaml`（回退模式的实验配置，把故障写在这里）和站点文件（body 里的标记要和探针 `expect_body` 对得上）。
私有 CA 与示例证书由 `scripts/ensure_certs.py` 生成后自动复制到 workspace 的 `certs/`，也可让玩家用 `issue-cert` 自己签发。

## 4. Docker 模式目前仅覆盖 01–05 关

Docker 模板不是 `labs/<id>/template/` 目录，而是由 `game/lab/docker_templates.py` 的 `_levelNN()` 按需生成到 `var/templates/<level_id>/`。
新关默认走纯 Python 回退模式；若确实要支持 Docker，在 `docker_templates.py` 的 `builders` 中注册一个生成函数，并在探针上加 `docker: { in_lab: true, ... }` 覆盖只能从实验网内访问的目标（黑洞 IP、CoreDNS）。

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
- [ ] 已在 `scripts/dev_smoke_all.py` 补「修复前失败 → 修复后通过」用例
- [ ] 修复前判定为失败（否则关卡等于白送）
- [ ] 修复后判定为通过
- [ ] 故意改坏 → 失败；改回 → 通过
- [ ] 没有新增任何"看玩家回答"的判据
- [ ] 不监听公网、不改宿主配置
- [ ] 故事、提示、复盘问题写人话，像资深同事在 pair review

> 注：部分内容可能由AI生成
