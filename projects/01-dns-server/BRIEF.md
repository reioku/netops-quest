# P1 · 自己实现一个权威 DNS

## 目标

实现一个权威 DNS 服务器，监听 `127.0.0.1:5390`（UDP 与 TCP 都要支持），能应答 A、CNAME、NS 查询，并拒绝区域传送。

## 必须实现

- A 记录：`app.project.lab` → `127.0.0.1`
- CNAME：`alias.project.lab` → `app.project.lab`（能链式解析到 A 记录更好，算加分项）
- NS：`project.lab` 的 NS 集合为 `ns1.project.lab`、`ns2.project.lab`
- TTL：所有应答 TTL ≤ 60 秒
- AXFR：对 `project.lab` 的 TCP 区域传送必须返回 REFUSED（rcode=5）

## 交付物

- 可运行的服务（启动命令写在 README 里）
- 一份 500 字复盘：报文解析、压缩指针、TCP 分帧各踩了什么坑

## 验收

```bash
python scripts/accept_project.py projects/01-dns-server --workspace ./my-dns
```

## 加分项

- 支持从配置文件加载记录，而不是硬编码
- 对畸形报文不崩溃，并写日志
- 补一个自己的合成查询测试

## 对应关卡

02（DNS 黑洞）、08（TTL）、15（悬空 CNAME）、20（幽灵 NS）、21（AXFR）

> 注：部分内容可能由AI生成
