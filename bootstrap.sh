#!/bin/bash
set -Eeuo pipefail
umask 077
XRAY_VERSION=v26.11.9
CADDY_VERSION=2.11.9
XRAY_INSTALL_COMMIT=9d3ad49a3294d4c1d042f1fb6a16360b4d1befd1
XRAY_INSTALL_SHA256=91fd40e9b6f222b5819f3ba91f0bfb4bb8c4d425a7c0ffe9d8b155d25ed79609
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export PATH DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l

die() { echo "$*" >&2; exit 1; }
fetch() {
    curl -4fsSL --proto '=https' --proto-redir '=https' --connect-timeout 15 --max-time 240 --retry 3 -o "$2" "$1"
}
digest() {
    [[ $1 =~ ^[[:xdigit:]]{64}$ ]] || die "缺少有效的 SHA-256 校验值：$2"
    printf '%s  %s\n' "$1" "$2" | sha256sum -c --status || die "校验失败：$2"
}
[[ $EUID == 0 ]] || die '请以 root 用户执行。'
source /etc/os-release
[[ $ID == debian && $VERSION_ID == 12 ]] || die '此脚本面向 Debian 12。'
[[ -d /run/systemd/system ]] || die '需要 systemd。'
[[ -s /root/.ssh/authorized_keys ]] && ssh-keygen -lf /root/.ssh/authorized_keys >/dev/null || die '请先配置并通过独立连接确认 root 密钥登录。'
self=$(readlink -f -- "${BASH_SOURCE[0]}")
[[ -f $self ]] || die '请先保存完整的 bootstrap.sh，再通过 bash 执行。'
exec 8>/run/lock/proxy-bootstrap.lock
flock -n 8 || die '另一个 bootstrap 正在运行。'
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
repo=$(dirname "$self")
[[ $# == 2 && $1 == --install-fresh ]] || die '用法 bash bootstrap.sh --install-fresh /absolute/path/plan.json'
python3 "$repo/plan.py" "$2" "$tmp"
read -r SSH_PORT REALITY_PORT ORIGIN_PORT < "$tmp/ports"
read -r remote_ip remote_port local_ip old_port <<< "${SSH_CONNECTION:?请通过 SSH 部署}"
[[ $old_port == "$SSH_PORT" && $remote_ip != *:* && $local_ip != *:* ]] || die '须从计划中的 SSH 端口通过 IPv4 登录'
/usr/sbin/sshd -t
effective=$(/usr/sbin/sshd -T -C "user=root,host=$remote_ip,addr=$remote_ip,laddr=$local_ip,lport=$SSH_PORT")
grep -Fxq 'pubkeyauthentication yes' <<< "$effective" || die '请先启用公钥登录'
for path in /etc/proxy /opt/proxy /srv/sub /var/lib/proxy /etc/caddy /usr/local/etc/xray /usr/local/bin/xray /usr/bin/caddy /usr/local/sbin/{proxyctl,selftest,update-rules,update-cf-ips}; do
    [[ ! -e $path && ! -L $path ]] || die "仅支持新机，路径已存在 $path"
done
for port in "$REALITY_PORT" "$ORIGIN_PORT" 2019; do
    listeners=$(ss -H -ltn "sport = :$port")
    [[ -z $listeners ]] || die "TCP $port 已占用"
done
if command -v nft >/dev/null; then
    tables=$(nft list tables)
    [[ -z $tables ]] || die '已有 nftables 表，请使用空白专用主机'
fi
mkdir -p "$tmp/payload/bin" "$tmp/payload/docs"
for name in proxyctl proxy_render.py selftest update-rules update-cf-ips; do
    cp -- "$repo/bin/$name" "$tmp/payload/bin/"
done
cp -- "$repo/docs/"{ADMIN,USER_GUIDE}.md "$tmp/payload/docs/"
install -d -m 0700 /etc/proxy /etc/proxy/backup /etc/proxy/certs /etc/proxy/templates /var/lib/proxy
install -d -m 0755 /opt/proxy /opt/proxy/bin /opt/proxy/lib
snapshot="/etc/proxy/backup/$(date -u +%Y%m%dT%H%M%SZ)-bootstrap-$$"
save() {
    local path=$1
    if [[ -e $path || -L $path ]] && [[ ! -e $snapshot$path && ! -L $snapshot$path ]]; then
        install -d -m 0700 "$snapshot$(dirname "$path")"
        cp -a -- "$path" "$snapshot$path"
    fi
}
put() {
    local src=$1 path=$2 mode=$3 dir stage
    # Check both the content and its metadata before touching an existing file.
    if [[ ! -L $path ]] && cmp -s -- "$src" "$path" && [[ $(stat -c '%a:%u:%g' "$path") == "${mode#0}:0:0" ]]; then return; fi
    save "$path"
    dir=$(dirname "$path")
    [[ -d $dir ]] || install -d -m 0755 "$dir"
    stage=$(mktemp "$dir/.proxy-file.XXXXXXXX")
    install -o root -g root -m "$mode" -- "$src" "$stage"
    mv -fT -- "$stage" "$path"
}
write() { cat > "$tmp/write"; put "$tmp/write" "$1" "$2"; }
apt_cmd() { apt-get -q -y -o DPkg::Lock::Timeout=180 -o Dpkg::Options::=--force-confold "$@"; }
install_payload() {
    local src rel dst mode name
    while IFS= read -r -d '' src; do
        rel=${src#"$tmp/payload/"}
        case "$rel" in
            bin/*) dst=/opt/proxy/$rel; mode=0755;;
            lib/*) dst=/opt/proxy/$rel; mode=0644;;
            templates/*) dst=/etc/proxy/$rel; mode=0600;;
            docs/ADMIN.md|docs/USER_GUIDE.md|docs/NOTES.md)
                dst=/etc/proxy/${rel#docs/}; mode=0600
                if [[ $rel == docs/NOTES.md && -e $dst ]]; then continue; fi;;
            *) die "未知的部署文件：$rel";;
        esac
        put "$src" "$dst" "$mode"
    done < <(find "$tmp/payload" -type f -print0)
    for name in proxyctl selftest update-rules update-cf-ips; do
        dst=/usr/local/sbin/$name
        if [[ $(readlink -- "$dst" || :) != /opt/proxy/bin/"$name" ]]; then
            save "$dst"; ln -sfnT "/opt/proxy/bin/$name" "$dst"
        fi
    done
}
new_machine=false
[[ -f /var/lib/proxy/base-debian12-provisioned ]] || new_machine=true
if $new_machine; then
    install -d -m 0700 "$snapshot"
    tar -czf "$snapshot/etc-before-packages.tar.gz" --exclude=etc/proxy/backup -C / etc
fi
install_payload

# An unconfigured package must never expose its example config, even after an interrupted installation.
for service in xray caddy; do
    case "$service" in
        xray) required=/usr/local/etc/xray/config.json;;
        caddy) required=/etc/caddy/certs/origin.key;;
    esac
    # Xray's installer can also replace sibling drop-ins. Capture the whole directory before editing any child.
    if [[ $service == xray && -d /etc/systemd/system/xray.service.d ]]; then
        cp -a -- /etc/systemd/system/xray.service.d "$tmp/original-xray-dropins"
    fi
    {
        printf '[Unit]\nConditionPathExists=/etc/proxy/state.json\nConditionPathExists=%s\nStartLimitIntervalSec=0\n' "$required"
        printf '\n[Service]\nRestart=always\nRestartSec=3\nLimitNOFILE=1048576\n'
    } | write "/etc/systemd/system/$service.service.d/override.conf" 0644
done
# Debian's stock nftables unit flushes every table on stop. Only this deployment's tables belong to it.
write /etc/systemd/system/nftables.service.d/90-proxy.conf 0644 <<'UNIT'
[Unit]
ConditionPathExists=/etc/nftables.d/cloudflare.nft
[Service]
ExecStop=
UNIT
systemctl daemon-reload
if $new_machine; then
    apt_cmd update
fi
apt_cmd install --no-upgrade curl wget ca-certificates gnupg jq unzip openssl chrony nftables \
    fail2ban python3-systemd python3 python3-yaml unattended-upgrades uuid-runtime \
    debian-keyring debian-archive-keyring apt-transport-https iproute2 procps kmod

put "$tmp/deployment.json" /etc/proxy/deployment.json 0600
put "$tmp/users.txt" /etc/proxy/users.txt 0600
put "$tmp/site.json" /opt/proxy/site.json 0600
write /etc/apt/apt.conf.d/99-proxy-security 0644 <<'APT'
#clear Unattended-Upgrade::Allowed-Origins;
#clear Unattended-Upgrade::Origins-Pattern;
Unattended-Upgrade::Origins-Pattern {
    "origin=Debian,codename=${distro_codename}-security,label=Debian-Security";
};
Unattended-Upgrade::Automatic-Reboot "false";
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
APT
write /etc/sysctl.d/99-proxy.conf 0644 <<'SYSCTL'
net.core.default_qdisc = fq
net.ipv4.tcp_congestion_control = bbr
net.ipv6.conf.all.disable_ipv6 = 1
net.ipv6.conf.default.disable_ipv6 = 1
net.ipv4.ip_forward = 0
SYSCTL
modprobe tcp_bbr || :
modprobe sch_fq || :
sysctl --system >/dev/null
[[ $(sysctl -n net.ipv4.tcp_congestion_control) == bbr ]] || die '内核未启用 BBR。'
if [[ $(wc -l < /proc/swaps) -eq 1 ]]; then
    if [[ ! -e /swapfile ]]; then
        # Fully allocate blocks. swapon rejects sparse files.
        (set -o noclobber; : > /swapfile)
        chmod 0600 /swapfile
        dd if=/dev/zero of=/swapfile bs=1M count=1024 conv=fsync status=none
        mkswap /swapfile >/dev/null
    elif [[ -L /swapfile || ! -f /swapfile || $(blkid -p -s TYPE -o value /swapfile || :) != swap ]]; then
        die '发现既有 /swapfile，但无法识别为 swap。请检查后继续。'
    fi
    swapon /swapfile
fi
if awk 'NR>1 && $1=="/swapfile" {found=1} END {exit !found}' /proc/swaps &&
   ! awk '$1=="/swapfile" && $3=="swap" {found=1} END {exit !found}' /etc/fstab; then
    { cat /etc/fstab; printf '\n/swapfile none swap sw 0 0\n'; } > "$tmp/fstab"
    put "$tmp/fstab" /etc/fstab 0644
    systemctl daemon-reload
fi
write /etc/systemd/journald.conf.d/size.conf 0644 <<'UNIT'
[Journal]
SystemMaxUse=200M
UNIT
if $new_machine || [[ -e $snapshot/etc/systemd/journald.conf.d/size.conf ]]; then systemctl restart systemd-journald; fi
write /etc/chrony/sources.d/proxy.sources 0644 <<'NTP'
server time.cloudflare.com iburst
NTP
systemctl enable --now chrony.service apt-daily.timer apt-daily-upgrade.timer
chronyc reload sources

firewall_config() {
    local ports=$1
    cat <<NFT
#!/usr/sbin/nft -f
# Managed by relay-kit
table inet filter
delete table inet filter
include "/etc/nftables.d/cloudflare.nft"
table inet filter {
  chain input {
    type filter hook input priority filter; policy drop;
    iifname "lo" accept
    ct state established,related accept
    ct state invalid drop
    ip protocol icmp accept
    tcp dport $ports accept
    tcp dport $REALITY_PORT accept
    ip saddr @cf_v4 tcp dport $ORIGIN_PORT accept
  }
  chain forward { type filter hook forward priority filter; policy drop; }
  chain output { type filter hook output priority filter; policy accept; }
}
NFT
}
firewall_config "$SSH_PORT" > "$tmp/nft-final"
update-cf-ips --config "$tmp/nft-final"
systemctl enable --now nftables.service
printf '\n=== 保持当前 SSH 会话打开。请立即从第二个新会话使用公钥连接端口 %s，成功后才能关闭旧会话。===\n\n' "$SSH_PORT"
write /etc/fail2ban/jail.d/sshd.local 0644 <<JAIL
[sshd]
enabled = true
backend = systemd
port = $SSH_PORT
banaction = nftables-multiport
JAIL
# Start the nftables action with the jail, so the table can be checked before the first ban.
write /etc/fail2ban/action.d/nftables-multiport.local 0644 <<'F2B'
[Init]
actionstart_on_demand = false
F2B
systemctl enable --now fail2ban.service
if $new_machine || [[ -f $snapshot/etc/fail2ban/jail.d/sshd.local || -f $snapshot/etc/fail2ban/action.d/nftables-multiport.local ]]; then
    systemctl restart fail2ban.service
fi
for ((i=0; i<12; i++)); do if fail2ban-client status sshd >/dev/null 2>&1; then break; fi; sleep 1; done
fail2ban-client status sshd >/dev/null
if ! nft list tables | grep -q 'f2b-table'; then systemctl restart fail2ban.service; fi

version_xray() { [[ -x /usr/local/bin/xray ]] && /usr/local/bin/xray version | awk 'NR==1 {print "v"$2}'; }
version_caddy() { dpkg-query -W -f='${db:Status-Status} ${Version}\n' caddy 2>/dev/null | awk '$1=="installed" {print $2}'; }
xconfig=/usr/local/etc/xray/config.json
cconfig=/etc/caddy/Caddyfile
if [[ $(version_xray || :) != "$XRAY_VERSION" || ! -s /usr/local/share/xray/geoip.dat || ! -s /usr/local/share/xray/geosite.dat || ! -f /etc/systemd/system/xray.service ]]; then
    for path in /usr/local/bin/xray /usr/local/share/xray /usr/local/etc/xray /etc/systemd/system/xray{,@}.service /etc/systemd/system/xray@.service.d; do save "$path"; done
    if [[ -d $tmp/original-xray-dropins ]]; then
        install -d -m 0700 "$snapshot/etc/systemd/system/xray.service.d"
        cp -aT -- "$tmp/original-xray-dropins" "$snapshot/etc/systemd/system/xray.service.d"
    fi
    restart_x=false; systemctl is-active --quiet xray && restart_x=true
    had_xconfig=false; [[ -e $xconfig ]] && had_xconfig=true
    # Upstream installs its {} example only when it creates the directory itself.
    [[ -d /usr/local/etc/xray ]] || install -d -m 0755 /usr/local/etc/xray
    fetch "https://raw.githubusercontent.com/XTLS/Xray-install/$XRAY_INSTALL_COMMIT/install-release.sh" "$tmp/xray-install"
    digest "$XRAY_INSTALL_SHA256" "$tmp/xray-install"
    # This pinned upstream installer checks the archive against SHA2-256 in its release .dgst.
    opts=(install --version "$XRAY_VERSION" --without-logfiles)
    if [[ $(version_xray || :) == "$XRAY_VERSION" ]]; then opts+=(--force); else opts+=(--manually-restart-later); fi
    (umask 022; bash "$tmp/xray-install" "${opts[@]}")
    if ! $had_xconfig; then rm -f -- "$xconfig"; fi
    if $restart_x && [[ ! " ${opts[*]} " == *" --force "* ]]; then systemctl restart xray; fi
fi
[[ $(version_xray) == "$XRAY_VERSION" && -s /usr/local/share/xray/geoip.dat && -s /usr/local/share/xray/geosite.dat ]] || die 'Xray 版本或地理数据不完整。'

if [[ $(version_caddy || :) != "$CADDY_VERSION" ]]; then
    save /etc/caddy
    had_cconfig=false; [[ -e $cconfig ]] && had_cconfig=true
    fetch 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' "$tmp/caddy-key.asc"
    # Verify the official signing key independently from APT's signed repository metadata.
    digest 783dfee04b19e851a928cd87b34710213ebbe7628f98d9f34595ab83be578c00 "$tmp/caddy-key.asc"
    gpg --batch --yes --dearmor -o "$tmp/caddy-key.gpg" "$tmp/caddy-key.asc"
    put "$tmp/caddy-key.gpg" /usr/share/keyrings/caddy-stable-archive-keyring.gpg 0644
    write /etc/apt/sources.list.d/caddy-stable.list 0644 <<'APT'
deb [signed-by=/usr/share/keyrings/caddy-stable-archive-keyring.gpg] https://dl.cloudsmith.io/public/caddy/stable/deb/debian any-version main
APT
    apt_cmd update
    # Resolve only in the verified upstream repository. APT checks its signed SHA-256 for the .deb.
    apt-cache madison caddy | awk -F'|' -v v="$CADDY_VERSION" '{gsub(/^[ ]+|[ ]+$/,"",$2)} $2==v && $3~/dl[.]cloudsmith[.]io\/public\/caddy\/stable/ {ok=1} END {exit !ok}' ||
        die "官方 APT 仓库中没有 caddy=$CADDY_VERSION。"
    apt_cmd install --allow-downgrades --allow-change-held-packages "caddy=$CADDY_VERSION"
    if ! $had_cconfig; then rm -f -- "$cconfig"; fi
fi
[[ $(version_caddy) == "$CADDY_VERSION" ]] && /usr/bin/caddy version | awk -v v="v$CADDY_VERSION" 'NR==1 && $1==v {found=1} END{exit !found}' || die 'Caddy 实际版本不符。'
apt-mark hold caddy >/dev/null
systemctl daemon-reload
for service in xray caddy; do
    user=$(systemctl show "$service" --value -p User)
    [[ -n $user && $user != root && $(id -u "$user") != 0 ]] || die "$service 没有使用独立的非 root 账户。"
done
for dir in /srv/sub /srv/sub/s /srv/sub/r; do
    [[ -d $dir ]] || install -d -m 0755 "$dir"
done
write /etc/proxy/VERSIONS 0600 <<VERSIONS
Xray $XRAY_VERSION
Caddy v$CADDY_VERSION
VERSIONS

for command in selftest update-rules update-cf-ips; do
    {
        printf '[Unit]\nDescription=Proxy %s\nWants=network-online.target\nAfter=network-online.target\n' "$command"
        case "$command" in
            selftest)
                printf 'ConditionPathExists=/etc/proxy/state.json\nConditionPathExists=/etc/caddy/certs/origin.key\n'
                printf 'ConditionPathExists=/usr/local/etc/xray/config.json\n';;
            update-rules) printf 'ConditionPathExists=/etc/proxy/state.json\n';;
        esac
        printf '\n[Service]\nType=oneshot\nUMask=0077\nExecStart=/opt/proxy/bin/%s\n' "$command"
        if [[ $command == selftest ]]; then printf 'TimeoutStartSec=4min\n'; else printf 'TimeoutStartSec=15min\n'; fi
    } | write "/etc/systemd/system/proxy-$command.service" 0644
    {
        printf '[Unit]\nDescription=Schedule proxy %s\n\n[Timer]\n' "$command"
        case "$command" in
            selftest) printf 'OnBootSec=5min\nOnUnitActiveSec=5min\nAccuracySec=10s\n';;
            update-rules) printf 'OnCalendar=*-*-* 20:00:00 UTC\nPersistent=true\nRandomizedDelaySec=30min\n';;
            update-cf-ips) printf 'OnCalendar=*-*-* 21:00:00 UTC\nPersistent=true\nRandomizedDelaySec=30min\n';;
        esac
        printf '\n[Install]\nWantedBy=timers.target\n'
    } | write "/etc/systemd/system/proxy-$command.timer" 0644
done
systemctl daemon-reload
systemctl enable xray.service caddy.service
systemctl enable --now proxy-selftest.timer proxy-update-rules.timer proxy-update-cf-ips.timer
chronyc tracking
if ! chronyc waitsync 12 0 0 5; then die 'chrony 尚未同步。请确认 NTP 可达后重新执行。'; fi
if $new_machine; then date -u +%FT%TZ > /var/lib/proxy/base-debian12-provisioned; fi
echo '基础安装完成。请保持 SSH 会话，第二个会话确认登录后按 docs/DEPLOY.md 继续。'
