# 从空白 VPS 到首份订阅

每个阶段达到完成条件后再继续。以下服务器命令都在 root 的 IPv4 SSH 会话中执行。保留原会话，另开窗口检查新连接。不要把模板中的示例地址用于实际网络操作。

先读 [标准基准](BASELINE.md) 和 [参数分类](PARAMETERS.md)。仅有密码时先按 [SSH 初始化](SSH.md) 配置管理员公钥。

## 1. 先确认主机和回退路径

在提供商控制台核对 IP、SSH 主机指纹、应急控制台与快照。使用已配好的 SSH 别名连接，例如在管理电脑执行 `ssh -4 -o PasswordAuthentication=no my-vps`。用第二个窗口确认可独立登录。新机应有 root 公钥、Debian 12、systemd、Python 3、iproute2、util-linux 和 OpenSSH Server。

```bash
id -u
cat /etc/os-release
uname -m
printf '%s\n' "$SSH_CONNECTION"
ss -lntup
df -h /
swapon --show
command -v python3 ss flock ssh-keygen
if command -v nft >/dev/null; then nft list tables; fi
if command -v iptables-save >/dev/null; then iptables-save; fi
systemctl list-units --type=service --state=running
```

确认 UID 为 0，SSH_CONNECTION 第四列是 SSH 服务实际端口。缺基础工具时在已授权的空机上用 Debian APT 安装 python3、iproute2、util-linux、openssh-client。确认可访问 Debian 软件源、GitHub Releases、raw.githubusercontent.com、GitHub API、Cloudsmith、Cloudflare、NTP 和 REALITY 目标。默认断流内核还需 amd64、runuser、可执行的 /var/tmp、编译空间，以及访问 codeload.github.com、go.dev、Go 模块和校验服务的网络。核对 bootstrap.sh 的版本在上游仍可用，签名或校验值不符时停止。

**系统变更**　安装器会写 /etc/nftables.conf，默认拒绝外部入站和转发，只保留回环、已建立连接、IPv4 ICMP、SSH、节点及 Cloudflare IPv4 回源。它会关闭 IPv6 和 IP 转发，设置 BBR/fq、chrony、Fail2ban、安全更新、日志上限，没 swap 时创建 1 GiB swap，安装 Xray 和固定版本 Caddy，默认在首次发布前编译并安装支持按用户断流的开发版 Xray 并启用定时器。不会配置 SSH 口令或改变 SSH 端口。

有现存业务、容器、额外防火墙规则、依赖 IPv6 的管理链路、端口转发不一致、无法使用 BBR 或 swap 时停止。先做整机快照并记录编号。安装器只对部分冲突做自动判断，不能代替人工清点。

## 2. 准备私有计划

把已审阅的整个仓库用 SFTP 或 SCP 放到新机 /opt/relay-kit，确保归 root 所有且普通用户不可写。在该目录执行以下命令，首次创建后在仓库外修改副本。

```bash
cd /opt/relay-kit
umask 077
install -d -m 0700 /etc/relay-install
test -e /etc/relay-install/plan.json || install -m 0600 plan.example.json /etc/relay-install/plan.json
```

| 字段 | 如何选择 |
| --- | --- |
| domain / sub_host | Cloudflare 区域和专用子域名。小写，国际化域名用 Punycode。不要填协议或路径 |
| vps_ip | 实际公网 IPv4。三个示例保留域名及文档 IP 会被拒绝 |
| ssh_port | 现有 SSH 监听端口。若要改 SSH，先单独完成迁移并确认新连接 |
| xray_variant | 默认 disconnect，使用固定开发提交 760df39。选择 stable 使用正式版 676eaf6，只拒绝新认证。安装失败不会自动换版本 |
| reality_port | 节点 TCP 端口，客户端直接连接。示例 24443 |
| origin_port | Caddy 的 HTTPS 回源端口，示例 8443。Cloudflare 规则必须同步 |
| reality_sni / reality_dest | 示例为 www.amazon.com 和 www.amazon.com:443。优先选择相同主机，确认目标证书覆盖 SNI，支持 TLS 1.3 与 h2 |
| title / node | 订阅标题和节点名称，各 1–48 个字符。可用中英文、数字、空格、点、下划线和短横线 |
| users | 非空数组，长度就是正式用户数。唯一，1–32 位，小写字母开头，后续允许小写字母、数字、下划线和短横线。无需填写内部账号 |

端口用 JSON 整数，三者互异，避开 2019 和 61085，节点和回源使用 1024–65535。源站监听与公网端口须一致。执行 `python3 plan.py /etc/relay-install/plan.json` 只检查格式。需要核对目标时，将下面的变量改为计划值。

```bash
SNI=www.amazon.com
DEST=www.amazon.com:443
openssl s_client -connect "$DEST" -servername "$SNI" -tls1_3 -alpn h2 -verify_hostname "$SNI" -verify_return_error </dev/null
```

证书校验应成功且协商到 h2。计划通过后记录三条 TCP 映射。云防火墙允许管理来源到 SSH、客户端到节点、[Cloudflare IPv4](https://www.cloudflare.com/ips-v4) 到回源。若云端也维护 IP 白名单，须独立更新。

填完计划后按 [预检清单](PRECHECK.md) 在仓库根目录执行 `bash bin/preflight /etc/relay-install/plan.json`。排除冲突后才能开始安装。

## 3. 配置 Cloudflare

按 [场景与权限分支](CLOUDFLARE.md) 确认设置范围和回退方法。

1. 为 sub_host 建立指向 vps_ip 的 A 记录，打开代理。排除同名旧 A、AAAA 或冲突 CNAME。不要给节点流量加 CDN。
2. 新建 [Origin Rule](https://developers.cloudflare.com/rules/origin-rules/features/)，匹配表达式示例为 `(http.host eq "sub.example.com")`，替换成真实 sub_host。Destination port 设置为 Rewrite to 计划的 origin_port。保持 Host 和 SNI。客户端仍访问标准 HTTPS 443。
3. 按 [Origin CA 手册](https://developers.cloudflare.com/ssl/origin-configuration/origin-ca/) 签发覆盖 sub_host 的 PEM 证书。使用 Full (strict)，避免影响同区域其他站点。记录证书过期日期。私钥仅保存到受控位置，使用无口令 PEM，勿通过聊天传输。
4. 对该主机的 /s/ 路径绕过缓存，避免日志、分析工具记录带令牌的 URI。/r/ 可按响应头缓存。确认没有登录跳转或交互挑战阻挡客户端。

没有面板权限时交付上述配置单。可继续已授权的机器准备，证书未就绪前不要发布。

## 4. 安装和发布

在原 SSH 会话执行一次。安装中断时按 [阶段恢复](RECOVERY.md) 判断能否续装，禁止盲目重跑。

```bash
cd /opt/relay-kit
bash bootstrap.sh --install-fresh /etc/relay-install/plan.json
```

防火墙加载后立即另开新 SSH 会话再次确认登录，等安装命令成功后再发布，失败时保留原连接并通过控制台恢复。把证书和私钥安全上传到 /etc/relay-install/origin.pem 与 origin.key，权限 0600。下面每条命令成功后再继续，任何失败都先停止。

```bash
proxyctl init
install -m 0600 /etc/relay-install/origin.pem /etc/proxy/certs/origin.pem
install -m 0600 /etc/relay-install/origin.key /etc/proxy/certs/origin.key
proxyctl apply
update-rules
proxyctl traffic-init
systemctl enable --now proxy-traffic.service
proxyctl users
```

init 创建服务器密钥及内部账号。apply 读取正式名单，检查证书和候选配置，发布订阅并管理服务。update-rules 拉取规则。traffic-init 首次启用会重启 Xray，管理接口只监听本机 TCP 61085，不得放行公网。等待监控首次成功同步后，按[流量手册](TRAFFIC.md)设置月额度。默认不限量。新机无需额外升级内核，使用 `proxyctl status` 确认运行提交与计划一致。证书副本按管理员的密钥保管策略处理，运行时主副本保留在 /etc/proxy/certs。

## 5. 分层验收

仅在授权范围内执行。先按 [验收手册](ACCEPTANCE.md) 在仓库根目录执行 `/usr/bin/python3 -I bin/audit-config /etc/relay-install/plan.json`。偏差按 [排障手册](TROUBLESHOOTING.md) 定位，文件数量仅供辅助。下列是部署时的检查清单，不代表仓库已经实机测试。

| 层次 | 操作和成功条件 |
| --- | --- |
| 管理 | 第二个 IPv4 SSH 会话可独立连接，原会话仍保留 |
| 服务 | `proxyctl status` 显示 xray 和 caddy active，端口与计划一致。核对内核提交、断流能力和 splice 禁用状态 |
| 流量 | `proxyctl status` 最近采集正常，`proxyctl users` 名单与月额度正确 |
| 定时器 | `systemctl list-timers --all 'proxy-*'` 有自检、规则和回源 IP 三项 |
| 代理 | `selftest --check-only` 返回 HTTP 204。此项只覆盖服务器自检链路 |
| 订阅 | 从外部网络访问 `https://真实订阅域名/healthz` 返回 200 和 ok，随机不存在路径返回 404 |
| 文件 | `find /srv/sub/s -type f | wc -l` 应为用户数乘 3。不要输出文件名。规则目录应已有数据 |
| 客户端 | 管理员私下导入一份订阅，确认节点名称、规则下载、代理和直连各一项。分别记录已试的客户端 |
| 恢复 | 执行 `proxyctl backup` 并按管理员手册加密保存。记录版本、快照和证书到期日 |

只在受信任的交互终端查看个人链接。禁止将真实路径提交到在线订阅转换服务。按 AGENTS.md 模板交接。
