# 漏洞与真实事故对照表

11–16 关对应六类真实问题。每一关都在本机复现了**最小可判定**的故障形态，判据来自真实请求/证书/DNS 应答，而不是"玩家答对了什么"。

## 11 代理 ACL 的后缀匹配绕过

- **漏洞类别**：访问控制绕过（字符串匹配缺陷）。
- **本关复现**：`forward_proxy.match: suffix` 用 `host.endswith("backend.lab")` 判断，`evil-backend.lab` 因此被放行。
- **真实对应**：代理、防火墙、WAF 的域名白名单如果用后缀/包含匹配，攻击者注册相似域名即可穿过边界。
- **修复**：精确匹配，或按 `.` 切分后逐标签比较；需要支持子域时显式配置允许的父域。

## 12 Host 头注入（密码重置链接）

- **漏洞类别**：Host header injection。
- **本关复现**：`/reset` 用请求里的 `Host` 拼绝对链接，且应用是默认站点，任意 Host 都能打到它。
- **真实对应**：密码重置邮件里的链接指向攻击者域名，token 被窃取。参考 PortSwigger 的 [Password reset poisoning](https://portswigger.net/web-security/host-header/exploiting/password-reset-poisoning)、[Practical HTTP Host header attacks](https://www.skeletonscribe.net/2013/05/practical-http-header-attacks.html)。
- **修复**：配置固定的 canonical host，或对 Host 做白名单校验。

## 13 路径穿越（alias/路径拼接）

- **漏洞类别**：Path Traversal。
- **本关复现**：`unsafe_path_join: true` 时不做规范化与根目录包含检查，`/../secret.txt` 逃出站点根目录。
- **真实对应**：nginx `alias` 配置不当导致的目录穿越（CVE-2017-7529 同类问题）。参考 [Acunetix: Path traversal via misconfigured NGINX alias](https://www.acunetix.com/vulnerabilities/web/path-traversal-via-misconfigured-nginx-alias)、[Gixy: Alias path traversal](https://gixy.org/guides/path-traversal)。
- **修复**：规范化路径后校验仍在根目录内；配置层面保证 location 与 alias 的斜杠一致。

## 14 CORS 反射 Origin + 凭据

- **漏洞类别**：CORS 配置错误。
- **本关复现**：`reflect_origin: true` 把请求 Origin 原样写入 `Access-Control-Allow-Origin`，并允许凭据。
- **真实对应**：任意站点以登录用户身份读取接口数据。参考 [PortSwigger: CORS](https://portswigger.net/web-security/cors)、[Outpost24: Weaponizing permissive CORS](https://outpost24.com/blog/exploiting-permissive-cors-configurations)。
- **修复**：Origin 白名单；非必要不开启 `Access-Control-Allow-Credentials`。

## 15 悬空 CNAME（子域接管）

- **漏洞类别**：Dangling DNS / subdomain takeover。
- **本关复现**：`sub.lab.local` 仍是一条指向已下线外部服务的 CNAME。
- **真实对应**：记录还在、目标已不属于你，攻击者注册该外部服务即可接管子域。参考 [Microsoft: Prevent dangling DNS entries](https://learn.microsoft.com/en-us/azure/security/fundamentals/subdomain-takeover)、[DigiCert: Dangling DNS records](https://www.digicert.com/blog/dangling-dns-records-and-the-risk-of-domain-hijacking)。
- **修复**：下线服务时同步清理 DNS 记录；定期审计指向外部的 CNAME/MX/NS。

## 16 证书过期

- **问题类别**：运维事故（非漏洞，但同样致命）。
- **本关复现**：`expired.lab` 的证书 `notAfter` 已过期，握手校验失败。
- **真实对应**：Spotify（2020）、Microsoft Teams 等均有证书过期导致的服务中断。参考 [ThousandEyes: Impacts of an expired TLS certificate](https://www.thousandeyes.com/blog/impacts-expired-tls-certificate)、[Encryption Consulting: 10 Certificate Outages From Human Error](https://www.encryptionconsulting.com/10-cases-of-certificate-outages-involving-human-error)。
- **修复**：自动续期 + 到期告警；证书有效期正在缩短，人工跟踪必然出错。

## 说明

- 所有"攻击"都只在本机实验环境内、针对你自己启动的服务，默认只监听 127.0.0.1。
- 这些关卡的目标是**让你亲手复现并修掉**，而不是提供可武器化的利用工具；每关的判据都包含"正常流量仍然可用"，避免用"全拒"来假装修复。

> 注：部分内容可能由AI生成
