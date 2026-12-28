# P5 · 带配额的 AI 网关

## 目标

实现一个监听 `127.0.0.1:5395` 的 AI 网关：鉴权、按 Key 限流、超限返回 429。

## 必须实现

- `POST /v1/chat`，无 `Authorization` 或错误 Key → 401
- 合法 Key：`sk-project-1`、`sk-project-2`
- 每个 Key 60 秒内最多 3 次请求，第 4 次起返回 429，并带 `Retry-After` 头
- 合法请求返回 200，JSON 含 `model` 字段（值随意，但必须稳定）

## 交付物

- 可运行的网关 + 500 字复盘：为什么限流要按 Key 而不是全局

## 验收

```bash
python scripts/accept_project.py projects/05-ai-gateway --workspace ./my-gateway
```

## 加分项

- 响应头带 `x-request-id`，日志可按它检索
- 支持按 Key 配置不同配额
- 用并发请求验证限流没有竞态

## 对应关卡

10（429）、25（AI 网关鉴权）

> 注：部分内容可能由AI生成
