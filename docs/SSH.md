# 从首次登录到可恢复的 SSH 会话

先在提供商控制台核对主机指纹和紧急登录能力。本文 HOST、PORT 和 KEY 均为占位符。替换后执行。管理员在自己的终端输入密码或解锁密钥，AI 不接收密码、私钥或口令。

## 已有公钥

使用独立 TCP 连接，禁用连接复用和密码回退。在管理电脑执行以下命令两次，保留第一个会话。

```bash
ssh -4 -o ControlMaster=no -o ControlPath=none -o PreferredAuthentications=publickey -o IdentitiesOnly=yes -i KEY -p PORT root@HOST
```

在第二个会话确认 id -u 为 0，SSH_CONNECTION 的第 4 列与计划一致。安装器还要求 /root/.ssh/authorized_keys 有可解析的公钥。只使用外部密钥服务的机器须先确认管理员允许使用本地 authorized_keys。

## 只有密码或控制台

1. 在管理电脑优先复用已有的受控密钥。确需新建时，选择全新文件名并设置口令，例如 `ssh-keygen -t ed25519 -f KEY`。私钥留在管理电脑。只传 KEY.pub。
2. 经授权后，若有 ssh-copy-id，可由管理员运行 `ssh-copy-id -i KEY.pub -p PORT root@HOST`。无该工具时，通过 SFTP 或控制台将单行公钥存入仅 root 可读的 /run/relay-admin.pub。先用 `ssh-keygen -lf /run/relay-admin.pub` 与管理电脑上的公钥指纹比对，确认只有本人选定的一行且没有额外选项。
3. 手动方式下确认目标目录和文件均非符号链接，保留已有条目。在已授权的 root 会话使用下列命令。若文件已有同一密钥且带限制选项，应保留限制并停止追加。

```bash
umask 077
install -d -m 0700 -o root -g root /root/.ssh
touch /root/.ssh/authorized_keys
chmod 0600 /root/.ssh/authorized_keys
if grep -qxF -f /run/relay-admin.pub /root/.ssh/authorized_keys; then
    echo '公钥已存在'
elif [ "$?" -eq 1 ]; then
    printf '\n' >> /root/.ssh/authorized_keys
    cat /run/relay-admin.pub >> /root/.ssh/authorized_keys
else
    echo '读取失败，请先排查权限和文件路径' >&2
fi
```

4. 回到「已有公钥」独立登录。失败时保留原会话。检查 sshd -t、有效配置、Match User、AuthorizedKeysFile 和文件权限。若禁止 root 或公钥登录，先向管理员报告限制，不自动放开。无需为了复刻而启用密码登录。

## 确实需要换端口时

在基础安装前单独安排。确认用户授权，备份 sshd 配置，先在云端与主机放行新端口并保留旧端口。确认由 ssh.service 还是 ssh.socket 监听。常规 ssh.service 可在全局显式保留新旧两个 Port，检查 Include、ListenAddress 和 Match。先执行 `/usr/sbin/sshd -t`，通过后才可 `systemctl reload ssh`。套接字激活环境需按实际监听单元处理，不要照搬 reload。用新端口建立独立连接并更新计划，确认应急通道后才退役旧端口。失败时从原会话恢复旧配置。安装器的防火墙仅允许计划中的一个 SSH 端口。

参考 [OpenSSH sshd](https://man.openbsd.org/sshd.8) 和 [ssh-keygen](https://man.openbsd.org/ssh-keygen.1)。
