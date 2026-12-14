# 单节点部署基准

本文件和 [reference](../reference/) 约束部署结果。首次部署先填 [参数表](PARAMETERS.md)，再按 [部署手册](DEPLOY.md) 操作。未经明确要求不要为绕过错误修改分流、协议、系统策略或验收模板。遇到冲突时报告具体差异和影响。

## 必须保留的行为

| 层次 | 目标 |
| --- | --- |
| 主机 | Debian 12、systemd、IPv4，BBR + fq，禁用 IPv6 和转发。无 swap 时新建 1 GiB，有则保留。chrony 对时，journald 上限 200M，安全更新不自动重启 |
| 管理 | 现用 SSH 端口及登录策略，root 公钥可用，Fail2ban 保护该端口。仅当用户明确要求时调整 SSH。私有计划和凭据限管理员读取 |
| 网络 | nftables 默认丢弃入站和转发，允许回环、已建立连接、IPv4 ICMP、SSH、节点 TCP。订阅源站端口只限 Cloudflare IPv4。出站允许。外部订阅 HTTPS 443 |
| 服务 | Xray v26.11.9（默认 disconnect 提交 760df39，可选 stable 提交 676eaf6）、Caddy v2.11.9，各自以非 root 账号运行，开机启用，Restart=always，RestartSec=3，LimitNOFILE=1048576 |
| 节点 | 单个 VLESS 入站，0.0.0.0，raw TCP、REALITY、Vision、xver 0、show false、decryption none。HTTP/TLS/QUIC 嗅探仅用于路由。warning，关闭访问日志 |
| 出口 | DNS 为 1.1.1.1 和 8.8.8.8，DNS 和 freedom 均 UseIPv4。IPOnDemand，blackhole 阻断 geoip:private 和 bittorrent |
| Caddy | HTTP/1.1 与 HTTP/2，自管源站证书，关闭自动 HTTPS 和配置持久化。健康页 200，未知路径 404。订阅 no-store，更新间隔 24 小时，规则缓存 3600 秒 |
| 用户 | N 个正式账号和一个 _selftest，服务端按代号排序。每人 3 份订阅，内部账号无订阅。每份订阅只含本人的单一节点 |
| 月度流量 | SQLite 持久化，API 只监听 127.0.0.1:61085，禁用 Freedom splice。约 5 秒采集，东八区每月 1 日重置。仅未暂停且有余额或不限量的用户及自检账号进入 Xray，所有正式账号保留订阅。默认断开已有连接，正式版仅阻止新认证。断流效果须实测 |
| 维护 | 开机后 5 分钟起每 5 分钟自检，故障恢复有 30 分钟冷却。规则和 Cloudflare 地址分别从 UTC 20:00、21:00 起随机延迟最多 30 分钟，停机补跑 |

## 客户端基准

- [Clash/Mihomo](../reference/clash.example.yaml) 有 37 条有序规则。mixed-port 7890，禁止 LAN，TUN mixed、自动路由、严格路由、自动检测接口、劫持 TCP/UDP 53。fake-ip 198.18.0.1/16，海外 DoH 指向代理，国内 DoH 使用 RULES，Geo 文件 168 小时更新。保留 STUN/TURN 域名与端口规则。
- [Stash](../reference/stash.example.yaml) 有 27 条有序规则。follow-rule，STUN 走代理，5 组 MRS 每 604800 秒更新。不可把 Clash 的 DNS、TUN 字段照搬进 Stash。
- 两份 YAML 均保留 16 条优先域名规则、国内外 DNS 和私网例外、CN 直连、其余走代理。节点为 TCP、UDP 开启、TLS、Chrome 指纹、REALITY 公钥与 Short ID。各客户端字段名以参考文件为准。
- [Shadowrocket](../reference/shadowrocket.example.txt) 展示 Base64 解码后的一条 URI。名称用 UTF-8 百分号编码。没有独立的分流文件。

## 参考文件约定

六份文件为脱敏比较模板，不可直接上线。YAML 采用兼容 JSON 的写法。@字段@ 取自计划或私有状态，端口恢复整数。Xray 的 clients 原型按可用用户展开，含 _selftest。Caddy 标题分别使用 URL 编码和 Base64。nftables 引入动态网段文件。检查工具只读模板，不调用生产渲染器。禁止把现场输出复制到参考目录。
