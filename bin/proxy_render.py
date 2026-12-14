"""Deterministic service and subscription renderers. Install beside proxyctl."""

import base64
import json
from urllib.parse import quote, urlencode

import yaml

with open("/opt/proxy/site.json", encoding="utf8") as settings:
    SITE = json.load(settings)


class _Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data):
        return True


def as_yaml(data):
    return yaml.dump(data, Dumper=_Dumper, allow_unicode=True, sort_keys=False,
                     default_flow_style=False, width=180)


def as_json(data):
    return json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def xray(s, allowed=None):
    def inbound(tag, listen, port, stream, vision=False):
        clients = [{"id": u["uuid"], "email": name + "@" + tag,
                    **({"flow": "xtls-rprx-vision"} if vision else {})}
                   for name, u in sorted(s["users"].items())
                   if allowed is None or name in allowed or name == "_selftest"]
        return {"tag": "reality-in" if vision else "ws-in", "listen": listen, "port": port, "protocol": "vless",
                "settings": {"decryption": "none", "clients": clients},
                "streamSettings": stream,
                "sniffing": {"enabled": True, "destOverride": ["http", "tls", "quic"],
                             "routeOnly": True}}

    reality = {"network": "raw", "security": "reality",
               "realitySettings": {"show": False, "target": s["reality_dest"], "xver": 0,
                                   "serverNames": [s["reality_sni"]],
                                   "privateKey": s["reality_private"], "shortIds": [s["short_id"]]}}
    accounting = {} if allowed is None else {
        "api": {"tag": "quota-api", "listen": "127.0.0.1:61085",
                "services": ["StatsService", "HandlerService"]},
        "stats": {},
        "policy": {"levels": {"0": {"statsUserUplink": True, "statsUserDownlink": True}}}}
    return as_json({**accounting, "log": {"loglevel": "warning", "access": "none"},
                    "dns": {"servers": ["1.1.1.1", "8.8.8.8"], "queryStrategy": "UseIPv4"},
                    "inbounds": [inbound("reality", "0.0.0.0", s["reality_port"], reality, True)],
                    "outbounds": [{"tag": "direct", "protocol": "freedom",
                                   "settings": {"domainStrategy": "UseIPv4"}},
                                  {"tag": "block", "protocol": "blackhole"}],
                    "routing": {"domainStrategy": "IPOnDemand", "rules": [
                        {"type": "field", "ip": ["geoip:private"], "outboundTag": "block"},
                        {"type": "field", "protocol": ["bittorrent"], "outboundTag": "block"}]}})


def caddy(s, certdir="/etc/caddy/certs"):
    title = SITE["title"]
    # Caddy also interprets braces in tokens as placeholders. Match exact lengths without braces.
    token = "[a-f0-9]" * 32
    return f"""{{
    auto_https off
    persist_config off
    servers {{
        protocols h1 h2
    }}
    log {{
        level WARN
        exclude http.log.error http.log.access
    }}
}}

https://{s['sub_host']}:{SITE["origin_port"]} {{
    tls {certdir}/origin.pem {certdir}/origin.key
    handle /healthz {{
        respond "ok" 200
    }}
    @subscription path_regexp sub ^/s/{token}/(clash[.]yaml|stash[.]yaml|shadowrocket[.]txt)$
    handle @subscription {{
        root * /srv/sub
        header Cache-Control "no-store"
        header profile-update-interval "24"
        header Content-Disposition "attachment; filename*=UTF-8''{quote(title, safe='')}"
        header profile-title "base64:{base64.b64encode(title.encode()).decode()}"
        file_server
    }}
    @rule path_regexp rules ^/r/{token}/[A-Za-z0-9][A-Za-z0-9_.-]*$
    handle @rule {{
        root * /srv/sub
        header Cache-Control "public, max-age=3600"
        file_server
    }}
    handle {{
        respond 404
    }}
}}

"""


SELECT = "🚀 代理"
PROXY_DOMAINS = ("anthropic.com", "claude.ai", "claude.com", "claudeusercontent.com",
                 "claudemcpcontent.com", "clau.de", "browserleaks.com", "browserleaks.org",
                 "browserleaks.io", "dnsleaktest.com", "ipleak.net", "ipify.org",
                 "dnscheck.tools", "whoer.net", "webrtc.github.io", "test-ipv6.com")
ROUTING_OVERRIDES = []
ROUTING_OVERRIDES.extend(f"DOMAIN-SUFFIX,{name},{SELECT}" for name in PROXY_DOMAINS)
NODES = [SITE["node"]]
FILTER = ["*.lan", "+.local", "+.msftconnecttest.com", "+.msftncsi.com",
          "time.*.com", "ntp.*.com", "+.push.apple.com"]
DOMESTIC = ("223.5.5.5", "1.12.12.12")
OVERSEAS = ("1.1.1.1", "8.8.8.8")
DNS_ROUTES = [f"IP-CIDR,{ip}/32,{SELECT},no-resolve" for ip in OVERSEAS]
DOMESTIC_DNS_ROUTES = [f"IP-CIDR,{ip}/32,DIRECT,no-resolve" for ip in DOMESTIC]
# Match common STUN/TURN endpoints before geographic direct rules.
RTC_ROUTES = [rf"DOMAIN-REGEX,(^|\.)(stun|turn)s?[0-9]*\.,{SELECT}"]
RTC_ROUTES.extend(f"DST-PORT,{port},{SELECT}" for port in (3478, 5349, *range(19302, 19310)))
RULE_ASSETS = {"private-domain": "domain", "cn-domain": "domain", "noncn-domain": "domain",
               "private-ip": "ipcidr", "cn-ip": "ipcidr"}
CLIENT_FILES = ("clash.yaml", "stash.yaml", "shadowrocket.txt")


def client(s, name, stash):
    user = s["users"][name]
    base = f"https://{s['sub_host']}/r/{s['rules_token']}/"
    snifield = "sni" if stash else "servername"
    reality = {"name": NODES[0], "type": "vless", "server": s["vps_ip"], "port": s["reality_port"],
               "uuid": user["uuid"], "network": "tcp", "udp": True, "tls": True,
               "flow": "xtls-rprx-vision", snifield: s["reality_sni"], "client-fingerprint": "chrome",
               "reality-opts": {"public-key": s["reality_public"], "short-id": s["short_id"],
                                "support-x25519mlkem768": True}}
    proxies = [reality]
    groups = [{"name": SELECT, "type": "select", "proxies": NODES}]
    if not stash:
        groups.append({"name": "GLOBAL", "type": "select", "proxies": NODES})
    cfg = {"mode": "rule", "log-level": "warning", "ipv6": False, "proxies": proxies,
           "proxy-groups": groups}
    overseas = [f"https://{ip}/dns-query" for ip in OVERSEAS]
    domestic = [f"https://{ip}/dns-query" for ip in DOMESTIC]
    if not stash:
        overseas = [f"{url}#{SELECT}" for url in overseas]
        domestic = [f"{url}#RULES" for url in domestic]
    policy = {f"+.{name}": overseas for name in PROXY_DOMAINS}
    dns = {"nameserver": overseas, "fake-ip-filter": FILTER, "nameserver-policy": policy}
    if stash:
        for item in proxies:
            item.update({"benchmark-url": "https://www.gstatic.com/generate_204", "benchmark-timeout": 5})
        cfg["rule-providers"] = {
            k: {"behavior": behavior, "format": "mrs", "url": base + k + ".mrs", "interval": 604800}
            for k, behavior in RULE_ASSETS.items()}
        dns["follow-rule"] = True
        policy["rule-set:noncn-domain"] = overseas
        policy["rule-set:cn-domain"] = domestic
        policy["rule-set:private-domain"] = domestic
        cfg["rules"] = [f"PROTOCOL,STUN,{SELECT}", "RULE-SET,private-ip,DIRECT,no-resolve",
                        *DOMESTIC_DNS_ROUTES, "RULE-SET,private-domain,DIRECT",
                        "RULE-SET,noncn-domain," + SELECT, "RULE-SET,cn-domain,DIRECT",
                        "RULE-SET,cn-ip,DIRECT,no-resolve", "MATCH," + SELECT]
    else:
        policy["geosite:geolocation-!cn"] = overseas
        policy["geosite:private,cn"] = domestic
        dns.update({"enable": True, "ipv6": False, "enhanced-mode": "fake-ip",
                    "fake-ip-range": "198.18.0.1/16",
                    "default-nameserver": [f"https://{ip}/dns-query" for ip in OVERSEAS]})
        cfg["tun"] = {"enable": True, "stack": "mixed", "auto-route": True,
                      "strict-route": True, "auto-detect-interface": True,
                      "dns-hijack": ["any:53", "tcp://any:53"]}
        cfg.update({"mixed-port": 7890, "allow-lan": False, "unified-delay": True, "tcp-concurrent": True,
                    "profile": {"store-selected": True, "store-fake-ip": True},
                    "geodata-mode": False, "geo-auto-update": True, "geo-update-interval": 168,
                    "geox-url": {k: base + file for k, file in (("geoip", "geoip.dat"),
                          ("geosite", "geosite.dat"), ("mmdb", "country.mmdb"), ("asn", "GeoLite2-ASN.mmdb"))},
                    "sniffer": {"enable": True, "sniff": {"HTTP": {"ports": [80, "8080-8880"],
                           "override-destination": True}, "TLS": {"ports": [443, 8443]},
                           "QUIC": {"ports": [443, 8443]}}, "skip-domain": ["+.push.apple.com"]},
                    "rules": ["GEOIP,private,DIRECT,no-resolve", *RTC_ROUTES,
                              *DOMESTIC_DNS_ROUTES, "GEOSITE,private,DIRECT",
                              "GEOSITE,geolocation-!cn," + SELECT, "GEOSITE,cn,DIRECT",
                              "GEOIP,CN,DIRECT,no-resolve", "MATCH," + SELECT]})
    cfg["rules"] = ROUTING_OVERRIDES + DNS_ROUTES + cfg["rules"]
    cfg["dns"] = dns
    return as_yaml(cfg)


def shadowrocket(s, name):
    user = s["users"][name]
    def uri(scheme, auth, host, port, fields, tag):
        return f"{scheme}://{auth}@{host}:{port}?{urlencode(fields, quote_via=quote)}#{quote(tag, safe='')}"
    links = [
        uri("vless", user["uuid"], s["vps_ip"], s["reality_port"], {"encryption": "none", "flow": "xtls-rprx-vision",
            "security": "reality", "sni": s["reality_sni"], "fp": "chrome", "pbk": s["reality_public"],
            "sid": s["short_id"], "type": "tcp"}, NODES[0])]
    return base64.b64encode("\n".join(links).encode()).decode()
