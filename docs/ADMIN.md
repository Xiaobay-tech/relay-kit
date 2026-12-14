# 管理与恢复

## 哪个文件说了算

| 位置 | 作用 |
| --- | --- |
| /etc/relay-install/plan.json | 初次安装的私有输入。修改它不会自动改变在线服务 |
| /opt/proxy/site.json | 当前主机的回源端口、SSH 记录、订阅标题与节点显示名。只改端口字段不会更新防火墙 |
| /etc/proxy/deployment.json | 初始化使用的域名、地址、REALITY 参数 |
| /etc/proxy/state.json | 运行主状态，含密钥和用户凭据。禁止粘贴、手改或提交 |
| /etc/proxy/users.txt | 正式名单，初始化后由 proxyctl add 和 del 维护 |
| /var/lib/proxy/traffic.db | 月流量、额度、暂停状态和调整记录，详见[流量手册](TRAFFIC.md) |
| /etc/proxy/certs/ | 证书与私钥主副本，目录 0700、文件 0600 |
| /opt/proxy/bin/proxy_render.py | Xray、Caddy、三种订阅和分流策略生成器 |
| /usr/local/etc/xray/config.json、/etc/caddy/Caddyfile、/srv/sub | 生成结果，重新发布会覆盖 |
| /var/lib/proxy/selftest.json | 最近的自检历史与恢复动作 |

## 常用操作

在私密 root 终端操作。下表 alice 仅为示例，先替换成已有用户代号。变更前备份，避免并发操作。

| 需求 | 步骤 |
| --- | --- |
| 查看状态 | `proxyctl status`，再看 `systemctl list-timers --all 'proxy-*'` |
| 新增用户 | `proxyctl add alice 100G` 或 `proxyctl add alice unlimited` |
| 删除用户 | `proxyctl del alice`，保留账单，代号不可复用 |
| 私下取订阅 | `proxyctl links alice`。仅向本人交付对应客户端的一条链接 |
| 订阅泄露 | `proxyctl rotate alice` 换发该用户 UUID 和令牌，重新导入并按需清理 CDN 缓存 |
| 换证 | 将匹配的新 origin.pem 和 origin.key 安装到主副本目录，权限 0600，执行 `proxyctl apply` |
| 更换公网地址 | 确认新地址已路由到本机，执行 `proxyctl set-ip 新IPv4`，同步 Cloudflare A 记录、私有计划与客户端 |
| 回退应用配置 | 确认存在兼容快照后执行 `proxyctl rollback`，再核对用户和服务。可能重新激活此前撤销的凭据 |

用户或站点变更后同步维护私有计划，再按 [验收手册](ACCEPTANCE.md) 复核。完整文档位于源码目录 docs，服务器 /etc/proxy 附管理、用户和流量手册。

配置变更可能重启相关服务，安排维护窗口。更改域名、SSH 或节点端口涉及多个系统，不要直接改生成文件。当前安装器仅面向首次部署。

## 自动维护

- 每 5 分钟自检 REALITY。定时模式可在诊断后重启服务，同一服务有 30 分钟冷却。人工只查用 `selftest --check-only`。
- UTC 每日 20:00 起随机延迟至多 30 分钟更新规则，21:00 起同样更新 Cloudflare IPv4。对应北京时间次日 04:00、05:00 起。立即更新分别用 `update-rules`、`update-cf-ips`，后者会加载防火墙。
- Debian 安全更新不代替 Xray、固定版本 Caddy 或 Origin CA 证书维护。记录版本和到期日。升级时先在隔离新机检查上游包、签名与兼容性，不要跳过摘要检查或在生产机重跑 bootstrap。

## 备份与灾难恢复

1. `proxyctl backup` 将 /etc/proxy 主副本打包到 /root，排除历史 backup 目录，启用流量管理后还包含 SQLite 一致性副本。本机恢复保留当前账本，不回退用量。压缩包含全部身份、订阅令牌、证书私钥，**没有加密**。使用管理员已有加密工具离机保存，单独保存私有计划、/opt/proxy/site.json、仓库版本及 Cloudflare 设置。不要把归档作为公开附件。
2. 换机时先保留旧机。使用相同版本仓库、相同域名、节点与回源端口，在计划中替换新 IP 和实际 SSH 口。完成部署手册第 1 至 3 节的准备，暂不切换 DNS。第 4 节只执行基础安装并确认新 SSH 会话。
3. 将自己的可信备份安全放入新机受限目录，用 `proxyctl restore /绝对路径/备份.tar.gz` 代替新建用户步骤。还原会覆盖主状态并重新下载规则。已有账本的新机不会覆盖本机账本，迁移目标请在 restore 前保持未初始化。接着执行 `proxyctl set-ip 新IPv4`、`proxyctl traffic-init` 和 `systemctl enable --now proxy-traffic.service`。若旧机使用了开发内核，按[流量手册](TRAFFIC.md)恢复相同版本并复测长连接。核对监听端口、证书、用户数和防火墙后切换 DNS，按部署手册第 5 节验收，提醒客户端更新订阅。
4. 切换失败时恢复原 DNS 和回源规则，保留旧机直至客户端确认可用。**基础安装失败**时，保留 SSH 会话，按 [阶段恢复](RECOVERY.md) 判断能否续装。无法安全恢复时再考虑安装前整机快照。应用 rollback 不覆盖系统软件包、SSH、防火墙或 Cloudflare。整机还原会覆盖快照后其他改动，获得授权再执行。

## 按现象排查

| 现象 | 优先检查 |
| --- | --- |
| 新 SSH 连接失败 | 先保留已连接终端，核对安全组、sshd 监听、nftables 和 Fail2ban。不要清空整套规则 |
| 订阅 521/522 | Caddy 状态、A 记录、Origin Rule 目标端口、两层防火墙和 Cloudflare IPv4 列表 |
| TLS 525/526 | 证书是否覆盖 sub_host、证书和密钥是否匹配、有效期、SNI 与 Full (strict) |
| 健康页正常但订阅 404 | 检查用户是否被轮换、文件类型和目录权限，使用当前个人链接 |
| 节点正常但规则失败 | 查看 proxy-update-rules.service 最近结果、GitHub 下载限制、规则目录和缓存 |
| 订阅正常但节点失败 | 核对节点 IP、TCP 端口、NTP、SNI、目标可达性和客户端 REALITY 支持 |
| 摘要或签名不符 | 停止安装，独立核对上游发布记录和签名，不能用当前下载内容反向填入预期摘要 |

可在主机私密终端用 `journalctl -u 服务名 -n 50 --no-pager` 查看局部记录。对外只提供已脱敏的时间、组件和错误类别。
