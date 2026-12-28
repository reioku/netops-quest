# 01-host-vhost 一个 IP，两个站

**结果**：通过（3 星 · 提示 0 次 · 尝试 1 次）

## 探针与证据

### ✅ alpha-by-host
- 结论：全部检查通过
```http
GET / HTTP/1.1
Host: alpha.lab
HTTP/1.1 200 OK

<!doctype html>
<html><head><title>alpha</title></head>
<body><h1>ALPHA</h1><p>This is the alpha site.</p></body></html>

```

### ✅ beta-by-host
- 结论：全部检查通过
```http
GET / HTTP/1.1
Host: beta.lab
HTTP/1.1 200 OK

<!doctype html>
<html><head><title>beta</title></head>
<body><h1>BETA</h1><p>This is the beta site.</p></body></html>

```

### ✅ unknown-host-is-rejected
- 结论：全部检查通过
```http
GET / HTTP/1.1
Host: unknown.lab
HTTP/1.1 404 Not Found

DEFAULT 404: no vhost matched this Host header

```

## 知识点

- HTTP/1.1 一个 IP 可以承载无数站点，靠的是请求头里的 Host。
- Nginx 按 server_name 精确匹配；都不中就落到 default_server（第一个 server 块）。
- 陷阱：默认站点会吞掉所有未知 Host，让配置错误看起来像'串站'。

## 复盘问题

- 为什么浏览器地址栏里的域名会变成 Host 头？中间经过了几层？
- 如果有人直接用 IP 访问，nginx 会回哪个站？这一定是 bug 吗？

> 现实对应事故：共享主机/默认站点吞流量：上线新域名忘了配 server_name，流量被默认站接走。

> 注：部分内容可能由AI生成
