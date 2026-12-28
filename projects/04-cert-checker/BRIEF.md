# P4 · 批量证书检查器

## 目标

写一个命令行工具 `certcheck.py`，读取 PEM 证书，输出 JSON，判断是否过期、主机名是否被 SAN 覆盖。

## 必须实现

用法：`python certcheck.py --cert <pem> --host <hostname>`

输出 JSON 至少包含：

```json
{"subject_cn": "...", "san": ["..."], "not_after": "...", "expired": true, "hostname_ok": true}
```

判定规则：

- `expired`：`notAfter` 早于当前时间
- `hostname_ok`：主机名出现在 SAN 的 DNS 条目里（通配符按一层匹配）

## 交付物

- 工具 + 500 字复盘：CN 与 SAN 的区别、通配符边界

## 验收

把游戏里的三张证书复制到项目的 `certs/` 目录：

```bash
mkdir -p certs
cp ../../certs/expired.pem ../../certs/alpha.pem ../../certs/wildcard.pem certs/
python scripts/accept_project.py projects/04-cert-checker --workspace ./my-certcheck
```

## 加分项

- 支持 `--host` 多个主机名批量判定
- 输出剩余天数与到期告警阈值
- 支持从 `host:port` 在线取证书（SNI 可指定）

## 对应关卡

03（SNI）、04（SAN）、16（证书过期）

> 注：部分内容可能由AI生成
