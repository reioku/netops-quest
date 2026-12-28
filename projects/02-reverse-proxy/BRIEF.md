# P2 · 自己实现一个反向代理

## 目标

实现一个监听 `127.0.0.1:5391` 的反向代理，按 Host 分流到两个上游站点，并对慢上游设置合理超时。

## 必须实现

- `Host: alpha.project.lab` → 返回 `ALPHA`（200）
- `Host: beta.project.lab` → 返回 `BETA`（200）
- 未知 Host → 404（不能落到默认站点）
- 上游 `127.0.0.1:5392/slow` 会延迟 1 秒，代理必须能等到它（不能 504）
- 上游不可达时返回 502，而不是挂死

## 交付物

- 可运行的代理与上游（启动命令写在 README 里）
- 500 字复盘：502/504 的区别、超时怎么定

## 验收

```bash
python scripts/accept_project.py projects/02-reverse-proxy --workspace ./my-proxy
```

## 加分项

- 支持上游健康检查与自动摘除
- 记录每个请求的上游耗时
- 用 `--resolve` 设计一次"绕过 DNS"的对照实验

## 对应关卡

01（Host 分流）、05（反代上游）、09（代理超时）

> 注：部分内容可能由AI生成
