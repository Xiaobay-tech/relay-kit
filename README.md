# Relay Kit

让 AI 在一台空白的 Debian 12 VPS 上部署单节点、多用户的个人代理服务。提供可读源码、参数模板、操作顺序和失败处理。适合用自己的域名、自己的服务器和独立用户凭据部署。

**默认安装会编译开发版 Xray。** Debian 12 amd64 使用固定提交 `760df39`，支持按用户断开已有连接。选择正式版请在私有计划中写入 `"xray_variant": "stable"`。两个构建都显示 26.11.9，交付时使用 `proxyctl status` 查看实际运行提交号。

## 复制这段话给 AI

> 请先阅读仓库根目录 AGENTS.md、plan.example.json 和 docs/DEPLOY.md。按手册在我授权的新 VPS 上搭建服务。先调查环境，把还缺的参数一次问完，给出带默认值和影响范围的部署计划。保留现有 SSH 登录方式。不要把证书私钥、UUID、订阅链接或备份发进聊天。遇到手动步骤告诉我具体操作和完成条件。按照实际执行结果交接，区分已完成、尚未检查和失败项。

仅评估时，在提示词末尾加上「只给方案，不连接、不安装」。仓库可直接解压使用，不需要 GitHub 账号。**请交给 AI 整个目录，单独复制 bootstrap.sh 无法安装。**

## 流量怎么走

```text
客户端 ── TCP / VLESS + REALITY + Vision ──→ Xray ──→ IPv4 出口
客户端 ── HTTPS 443 ──→ Cloudflare ──→ Caddy 回源端口 ──→ /srv/sub
管理员 ── IPv4 SSH ──→ proxyctl ──→ Xray、Caddy、订阅文件
```

Cloudflare 只分发订阅与规则。节点地址就是公网 IPv4，对持有订阅的人可见。每名用户有独立 UUID 和订阅令牌，另有一个不发布订阅的自检账号。Clash/Mihomo 与 Stash 采用国内直连、海外代理的规则，含 Claude、DNS 与 WebRTC 专项路由。Shadowrocket 获得单节点链接，分流由客户端决定。

| 入口 | 内容 |
| --- | --- |
| [AI 操作约定](AGENTS.md) | 提问、权限、停止条件和交付格式 |
| [部署计划](plan.example.json) | 11 个必填字段和内核选项，示例地址不可上线 |
| [分步部署](docs/DEPLOY.md) | 新机、Cloudflare、证书、发布和验收 |
| [月度流量管理](docs/TRAFFIC.md) | 设置个人月额度、当月追加、查询账单、升级旧部署 |
| [管理员手册](docs/ADMIN.md) | 用户、更新、备份、迁移和排障 |
| [用户手册](docs/USER_GUIDE.md) | 三种客户端如何导入 |

## 从新机到交付

1. 对照 [固定基准](docs/BASELINE.md) 和 [可选参数](docs/PARAMETERS.md) 填好私有计划。首次登录按 [SSH 手册](docs/SSH.md) 准备公钥。
2. 按 [预检](docs/PRECHECK.md) 执行 `bash bin/preflight /etc/relay-install/plan.json`。完成 [Cloudflare 设置](docs/CLOUDFLARE.md) 和部署手册中的安装与发布。
3. 中断时先查 [阶段恢复](docs/RECOVERY.md) 和 [排障](docs/TROUBLESHOOTING.md)。仅限记录匹配且尚未初始化的同一次安装可使用 `--resume`。
4. 按 [验收手册](docs/ACCEPTANCE.md) 运行本地配置比较并单独核对服务和客户端。[参考模板](reference/) 使用占位符，禁止部署为实际配置。

## 按用户管理每月流量

完成[部署和启用](docs/DEPLOY.md)后，运行 `proxyctl users` 查看用量。账号永久有效，初始不限量。以已有用户 alice 为例：

```bash
proxyctl quota alice 100G
proxyctl topup alice 20G
proxyctl info alice
```

以上命令设置每月 100 GB，再给本月追加 20 GB。上传和下载合并计量，每月北京时间 1 日自动重置。约每 5 秒结算一次，可能超额。默认内核在额度耗尽时同时拒绝新认证并断开已有连接。正式版只拒绝新认证。详见[版本选择及升级说明](docs/TRAFFIC.md#长连接与版本选择)。旧部署请按[升级步骤](docs/TRAFFIC.md#从上一版升级)操作。

## 适用边界

使用 IPv4、systemd、可配置防火墙与 BBR 的专用虚拟机。安装会接管 nftables、关闭 IPv6 和 IP 转发、配置安全更新及定时任务。共享主机、Docker 宿主、已有业务、仅 IPv6 或只有密码登录的主机请勿直接安装。请先阅读部署手册中的变更清单。

本版支持用户月流量配额、自动维护和配置回滚，不提供收费、限速、到期停用或网页面板。版本锁定见 [bootstrap.sh](bootstrap.sh)，上游可用性需要在部署时确认。通用化版本尚未在全新 VPS 上完成端到端实测。

## 开源范围

仓库自有代码和文档采用 [MIT](LICENSE)。部署时另行下载 [Xray](https://github.com/XTLS/Xray-core)、[Caddy](https://github.com/caddyserver/caddy) 与 [MetaCubeX 规则](https://github.com/MetaCubeX/meta-rules-dat)，各自遵循上游许可。不要把运行目录、真实计划、私钥、备份或订阅加入仓库。
