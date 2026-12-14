# Cloudflare 交接清单

先记录受影响的 DNS、Origin Rule、缓存规则及 TLS 设置。只改计划中的主机。没有控制台权限时将下表交给域名管理员，保留待确认状态。不要索取全局 API Key。

| 场景 | 操作 | 完成条件 |
| --- | --- | --- |
| 域名尚未接入 | 由所有者在 Cloudflare 添加区域，核对现有 DNS、DNSSEC 和邮件记录后按提供商流程完成委派 | 区域 Active，原有业务正常。未获授权不改整个域的委派 |
| 已有区域 | 为 sub_host 创建代理开启的 A 记录，值为 vps_ip。若同名记录已用，另选子域名或先制定迁移计划 | 控制台显示正确源 IP 和代理已开启。外部解析一般返回边缘地址 |
| 端口改写 | Origin Rules 按主机名精确匹配，例如 `(http.host eq "sub.example.com")`。目标端口改写到 origin_port，保留 Host 与 SNI | 用户访问 443，Caddy 只收计划回源端口。核对后续规则没有覆盖它 |
| 证书 | Origin Server 中为 sub_host 创建 Origin CA 证书，选择 PEM。已有匹配证书可复用。私钥只存受控位置，按 DEPLOY 第 4 节上传 | 本地证书匹配主机名、有效期和私钥。记录换证日期 |
| TLS | 使用 Full (strict)。共享区域先评估其他站点，必要时仅针对该主机选择严格模式 | 不降低全域 TLS，不更改其他站点 |
| 缓存和访问 | 精确匹配该主机和 /s/ 前缀，缓存设置为 Bypass。/r/ 遵守源站缓存头。检查现有重定向、Access 与挑战策略 | 健康页和客户端可访问，不公开带令牌的 URI。不要全域关闭安全策略 |

若缺少端口改写能力、证书、域名权限或严格 TLS 条件，标记外部订阅阻塞。不要改用灰云、放开所有回源来源或跳过证书校验。源站证书用于 Cloudflare 到源站，不能用浏览器直连 IP 的结果代替边缘验收。

上线后从外网使用不含令牌的 /healthz 和不存在路径分别确认 200 ok、404。管理员私下确认实际订阅可更新且不被缓存。失败时按 [排障表](TROUBLESHOOTING.md) 定位。切换需回退时，按记录恢复该主机的规则与 DNS，确认旧机可用后再撤销新机资源。

官方说明见 [Origin Rules](https://developers.cloudflare.com/rules/origin-rules/features/)、[Origin CA](https://developers.cloudflare.com/ssl/origin-configuration/origin-ca/) 和 [Cache Rules](https://developers.cloudflare.com/cache/how-to/cache-rules/)。
