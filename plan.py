"""Validate the entire plan before bootstrap changes the host."""
import ipaddress
import json
from pathlib import Path
import re
import sys

def require(ok, message):
    if not ok:
        raise SystemExit(message)

def unique(pairs):
    require(len(dict(pairs)) == len(pairs), "重复的 JSON 键")
    return dict(pairs)

def hostname(value):
    return (isinstance(value, str) and len(value) <= 253 and "." in value
            and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
                    for part in value.split(".")) and not value.split(".")[-1].isdigit())

def load(path):
    data = json.loads(Path(path).read_text(encoding="utf8"), object_pairs_hook=unique)
    keys = set("domain sub_host vps_ip ssh_port reality_port origin_port reality_sni reality_dest title node users".split())
    require(isinstance(data, dict), "计划须为 JSON 对象")
    data.setdefault("xray_variant", "disconnect")
    require(set(data) == keys | {"xray_variant"}, "请严格使用 plan.example.json 的字段")
    require(data["xray_variant"] in ("disconnect", "stable"), "xray_variant 仅支持 disconnect 或 stable")
    for k in ("domain", "sub_host", "reality_sni"):
        require(hostname(data[k]), k + " 应为小写完整域名")
    require(data["sub_host"].endswith("." + data["domain"]) and
            data["domain"] not in ("example.com", "example.net", "example.org"), "请填写真实区域及其订阅子域名")
    dest = data["reality_dest"]
    require(isinstance(dest, str) and dest.endswith(":443") and hostname(dest[:-4]), "目标格式应为 hostname:443")
    addr = data["vps_ip"]
    try:
        ip = ipaddress.IPv4Address(addr)
    except ValueError:
        raise SystemExit("IPv4 格式错误")
    require(isinstance(addr, str) and ip.is_global and not ip.is_multicast, "请输入公网 IPv4")
    ports = [data[k] for k in ("ssh_port", "reality_port", "origin_port")]
    require(all(type(p) is int and 1 <= p <= 65535 and p not in (2019, 61085) for p in ports)
            and len(set(ports)) == 3 and ports[1] >= 1024 and ports[2] >= 1024,
            "端口必须互异，避开 2019 和 61085，代理及回源端口须在 1024–65535")
    users = data["users"]
    require(isinstance(users, list) and users and all(isinstance(u, str) and
            re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", u) for u in users)
            and len(set(users)) == len(users), "用户名无效、重复或列表为空")
    for key in ("title", "node"):
        value = data[key]
        require(isinstance(value, str) and value.strip() == value and
                re.fullmatch(r"[\w .-]{1,48}", value) and value.upper() not in
                {"GLOBAL", "DIRECT", "REJECT", "PASS", "COMPATIBLE"}, "无效名称 " + key)
    return data

if __name__ == "__main__":
    require(len(sys.argv) in (2, 3), "python3 plan.py PLAN [私有暂存目录]")
    plan = load(sys.argv[1])
    print("Xray 计划内核", plan["xray_variant"])
    if len(sys.argv) == 2:
        print(f"参数格式通过，共 {len(plan['users'])} 位用户。尚未检查网络和主机。")
    else:
        out = Path(sys.argv[2])
        (out / "xray_variant").write_text(plan.pop("xray_variant") + "\n")
        (out / "users.txt").write_text("\n".join(plan.pop("users")) + "\n")
        (out / "ports").write_text(" ".join(str(plan[k]) for k in ("ssh_port", "reality_port", "origin_port")) + "\n")
        settings = {k: plan.pop(k) for k in ("origin_port", "title", "node", "ssh_port")}
        (out / "site.json").write_text(json.dumps(settings))
        (out / "deployment.json").write_text(json.dumps(plan))
