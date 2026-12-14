# 月度流量管理

每人每月有独立额度，账号永久有效。用量为经过节点的上传与下载之和，国内直连和订阅下载不计入。计量从启用时开始，旧用量无法补录。每月北京时间 1 日零点后的首次成功同步切到新月份。跨月的一次采样记到结束时所在月份。

## 新机启用

按[部署手册](DEPLOY.md)完成证书安装、首次发布和规则更新。以 root 执行以下命令，每步成功后再继续。首次启用会重启 Xray。默认所有正式账号不限量，内部自检账号不计费。只有 root 应能读取账本。

```bash
proxyctl traffic-init
systemctl enable --now proxy-traffic.service
proxyctl status
proxyctl users
```

等监控完成一次成功采集，再设置额度。不要向公网转发仅绑定 127.0.0.1 的 TCP 61085。此接口可以修改用户，服务器不应与不受信任的本地用户共用。

## 常用命令

以 alice 为例。1 GB 为 10 亿字节。支持 500M、1.5G、1T 等十进制容量，必须对应正整数字节。

| 命令 | 效果 |
| --- | --- |
| `proxyctl users` | 查看当前正式用户的额度、实际用量和状态 |
| `proxyctl info alice` | 查看本月计费用量、超额及累计实际用量 |
| `proxyctl history alice` | 查看月度账单和调整记录 |
| `proxyctl add alice 100G` | 创建新账号，首月给完整月额度 |
| `proxyctl quota alice 200G` | 从当月起修改固定月额度，已有用量和追加保留 |
| `proxyctl quota alice unlimited` | 取消限额，继续计量 |
| `proxyctl topup alice 50G` | 只给本月追加 50 GB，不结转。余额转正后自动恢复，手动暂停优先 |
| `proxyctl reset alice` | 抵扣本月截至当前的实际用量，不删除历史或追加额度 |
| `proxyctl disable alice` | 手动暂停，跨月仍暂停 |
| `proxyctl enable alice` | 解除手动暂停，额度耗尽仍不可用 |
| `proxyctl links alice` | 在私人交互终端查看个人订阅 |
| `proxyctl del alice` | 删除认证和订阅，保留历史，停止生成新月份账单。新用户使用新代号 |

例如月额度 100 GB，实际使用 120 GB，追加 50 GB 后剩余 30 GB。改回限额时会计入不限量期间的本月用量。暂停和恢复不轮换凭据。增删用户后同步私有计划中的 users，额度只在账本维护。若提示账本已提交但同步报错，先看 history 和状态，避免重复追加。

## 长连接与版本选择

默认 `disconnect` 在 Debian 12 amd64 上编译 [Xray 上游提交 760df39](https://github.com/XTLS/Xray-core/commit/760df396ed580adedde39b63721a9506c79414a4)。这是开发版。安装器先用正式版安装服务与地理数据，再于首次发布前替换程序。若编译或提交核对失败，安装会停止。可显式选择 `stable` 保留正式版 676eaf6，此时只能拒绝新认证。两者的版本号均为 26.11.9。

**仅已有正式版部署升级时**才需要下面的命令。切换前准备快照，确认有足够内存、磁盘、网络和维护窗口。下列命令会联网下载源码和 Go 工具链、编译依赖、检查配置、备份原程序并重启 Xray。

```bash
/opt/proxy/bin/upgrade-xray-disconnect --build-and-activate
```

源码和工具链锁定 SHA-256，下载或校验失败时停止。切换后将私有计划的 xray_variant 同步为 disconnect，用 `proxyctl status` 核对实际运行的提交号、断流能力和 splice 设置。运行文件与磁盘不一致或提交号无法识别时，能力显示未知，审计不会通过。切换阶段失败会尝试恢复旧程序。保留输出中的备份路径。升级前后都要保留 systemd 中的 `XRAY_BUF_SPLICE=disable`，避免持续下载结束时才入账。关闭该优化可能增加 CPU 开销。

## 故障处理

监控每约 5 秒同步一次，缓冲和采样会导致超额，异常断电可能漏掉最后一次采样。服务重启后按新的 Xray 进程代次计算增量。不要用其他工具清零计数器。

`proxyctl status` 显示最近采集和同步成功时间、失败次数、保护状态。超过 30 秒未成功即显示异常。连续失败 3 次时写本机严重告警，尝试暂停限额账号，每 60 次失败再告警。账本不可读时只保留上次确认的不限量账号，没有缓存则只保留内部自检账号。恢复后按余额和手动暂停状态同步。进程停止、API 故障或配置事务未完成时可能无法及时停用。请查看 `journalctl -u proxy-traffic.service -n 30 --no-pager`。不向外部平台发送通知。

账本及标记位于 /var/lib/proxy/traffic.db 和 /var/lib/proxy/traffic.enabled。两者不一致时停止操作，先排查磁盘和备份，勿手改或清空。配置回滚保留本机账本。私有备份包含凭据和一致的账本副本，应加密离机保存。新机迁移先 restore，再按[管理员手册](ADMIN.md)启动监控，避免先初始化空账本。

## 从上一版升级

适用于未修改的 0b50137 或 ff56c84 部署。后者只更新管理工具和文档，保留已有监控、凭据、账本和运行内核。先运行旧版 `proxyctl backup` 并保存整机快照，确认没有待发布的名单、没有运行中的配置事务、首次启用时 61085 未占用。将新版本解压到独立的 root 私有目录。不要在生产机重跑 bootstrap。

从新仓库根目录执行 `bash bin/install-traffic --upgrade`。安装器核对旧脚本，保存备份并放置新文件，不启动服务。首次启用时执行本页的新机启用步骤。已有监控的部署先看 `proxyctl status`。如保留正式版，在私有计划里明确选择 stable；如需切换则执行上面的升级步骤。最后按[验收手册](ACCEPTANCE.md)核对。安装中断时保留备份，核对现场后再处理。若尚未启用可从安装器输出的备份恢复旧脚本并移除新增的单元和配置片段，再执行 systemctl daemon-reload。已开始计量时先保留当前账本和私有备份，恢复旧版本会失去配额控制。
