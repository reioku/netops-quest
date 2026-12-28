# P3 · 自己实现一个 CONNECT 正向代理

## 目标

实现一个监听 `127.0.0.1:5393` 的正向代理：支持 CONNECT 隧道，并按目标主机做 ACL。

## 必须实现

- `CONNECT 127.0.0.1:5394` → 返回 200，隧道内能取到 `BACKEND`
- `CONNECT evil.project.lab:5394` → 返回 403（ACL 拒绝）
- 普通 HTTP 转发可选，但 CONNECT 必须真实转发字节

## 交付物

- 可运行的代理与后端（后端可用任意静态服务，返回 `BACKEND`）
- 500 字复盘：隧道建立后代理还能看到什么、ACL 怎么匹配才不会被相似域名绕过

## 验收

```bash
python scripts/accept_project.py projects/03-connect-proxy --workspace ./my-proxy
```

## 加分项

- 支持 ACL 热加载
- 记录每条隧道的字节计数
- 用相似域名（`evil-backend.project.lab`）自测绕过

## 对应关卡

06（CONNECT 隧道）、11（ACL 后缀绕过）

> 注：部分内容可能由AI生成
