"""Monthly accounting. Callers hold /run/lock/proxyctl.lock exclusively."""
import datetime as dt
import json
import re
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

DB = Path("/var/lib/proxy/traffic.db")
MARK = DB.with_suffix(".enabled")
STATE = Path("/etc/proxy/state.json")
ZONE = dt.timezone(dt.timedelta(hours=8))
TAG = "-tag=reality-in"
INTERNAL = "_selftest"
LIMIT = 10**18
READ = ("users", "history", "info")
EDIT = ("quota", "topup", "reset", "disable", "enable")


class Error(Exception):
    pass


def require(ok, msg):
    if not ok:
        raise Error(msg)


def arguments(commands):
    for cmd in (*READ, *EDIT, "add", "del", "traffic-init", "traffic-sync"):
        p = commands.add_parser(cmd)
        if cmd in (*EDIT, "info", "history", "add", "del"):
            p.add_argument("user")
        if cmd in ("add", "quota", "topup"):
            p.add_argument("amount", help="十进制容量，如 500M、1.5G、1T，月额度可用 unlimited")


def amount(value, unlimited=True):
    if unlimited and value.lower() == "unlimited":
        return None
    m = re.fullmatch(r"([0-9]{1,15})(?:\.([0-9]{1,6}))?([KMGT])B?", value.upper())
    require(m, "请输入十进制容量，例如 500M、1.5G、1T")
    frac = m[2] or ""
    n, rem = divmod(int(m[1] + frac) * 1000 ** (" KMGT".index(m[3])), 10**len(frac))
    require(not rem and 0 < n <= LIMIT, "容量必须为正整数字节，且不超过 1 EB")
    return n


def size(value):
    if value is None:
        return "不限"
    if 0 < value < 10000000:
        return f"{value:,} B"
    return f"{value/10**9:.3f} GB"


def now():
    return dt.datetime.now(ZONE).isoformat(timespec="seconds")


def enabled():
    if MARK.is_file() != DB.is_file():
        raise Error("流量账本与启用标记不一致，请先恢复，禁止自动放开额度")
    return MARK.is_file()


def connect(create=False):
    db = sqlite3.connect(DB.as_uri() + ("?mode=rwc" if create else "?mode=rw"), uri=True)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA synchronous=FULL")
    db.execute("PRAGMA foreign_keys=ON")
    return db


def initialize(names):
    if enabled():
        return
    with closing(connect(True)) as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS accounts(
          name TEXT PRIMARY KEY, quota INTEGER CHECK(quota>0),
          paused INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS months(
          name TEXT REFERENCES accounts, period TEXT, base INTEGER,
          bonus INTEGER NOT NULL DEFAULT 0, up INTEGER NOT NULL DEFAULT 0,
          down INTEGER NOT NULL DEFAULT 0, waived INTEGER NOT NULL DEFAULT 0,
          PRIMARY KEY(name, period));
        CREATE TABLE IF NOT EXISTS counters(
          name TEXT PRIMARY KEY, instance TEXT, up INTEGER, down INTEGER);
        CREATE TABLE IF NOT EXISTS events(
          time TEXT, name TEXT, action TEXT, amount INTEGER);
        PRAGMA user_version=1;
        """)
        with db:
            for name in names:
                if name != INTERNAL:
                    db.execute("INSERT OR IGNORE INTO accounts(name) VALUES(?)", (name,))
            periods(db, now()[:7])
    MARK.write_text("1\n")


def deployed():
    return set(json.loads(STATE.read_text())["users"]) - {INTERNAL}


def unlimited():
    with closing(connect()) as db:
        return deployed() & {r[0] for r in db.execute(
            "SELECT name FROM accounts WHERE quota IS NULL AND paused=0")}


def periods(db, period, names=None):
    # The deployed roster is authoritative, including after restore/rollback.
    names = deployed() if names is None else set(names) - {INTERNAL}
    db.executemany("""INSERT OR IGNORE INTO months(name,period,base)
        SELECT name,?,quota FROM accounts WHERE name=?""", ((period,n) for n in names))


def rows(db, period):
    return {r["name"]: r for r in db.execute("""SELECT m.*,a.paused
        FROM months m JOIN accounts a USING(name) WHERE period=?""", (period,))}


def remaining(r):
    if r["base"] is None:
        return None
    return max(0, r["base"] + r["bonus"] + r["waived"] - r["up"] - r["down"])


def status(r):
    return "已暂停" if r["paused"] else "已耗尽" if remaining(r) == 0 else "正常"


def allowed(state):
    if not enabled():
        return None
    with closing(connect()) as db, db:
        period = now()[:7]
        periods(db, period, state["users"])
        data = rows(db, period)
        require(set(state["users"]) - {INTERNAL} <= data.keys(),
                "有用户未分配额度，请使用 proxyctl add 或恢复配套账本")
        return {n for n, r in data.items() if n in state["users"] and status(r) == "正常"}


def api(command, *args, payload=None):
    result = subprocess.run(["/usr/local/bin/xray", "api", command,
                             "--server=127.0.0.1:61085", "--timeout=3", *args],
                            input=json.dumps(payload).encode() if payload else b"",
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5)
    require(result.returncode == 0, "Xray 本地接口不可用：" + command)
    if payload is None and command != "rmu":
        return json.loads(result.stdout)


def instance():
    ident = subprocess.check_output(["systemctl", "show", "xray", "-p", "InvocationID",
                                     "--value"], timeout=4).decode().strip()
    require(re.fullmatch("[0-9a-f]{32}", ident), "无法判断 Xray 进程代次")
    return ident


def sample():
    if not enabled():
        return
    generation = instance()
    response = api("statsquery", "-pattern=user>>>")
    require(instance() == generation, "采集期间 Xray 已重启，下次重新采集")
    values = {}
    for item in response.get("stat") or []:
        match = re.fullmatch(r"([a-z][a-z0-9_-]*)@reality>>>traffic>>>(uplink|downlink)",
                             item["name"].removeprefix("user>>>"))
        if match:
            v = int(item.get("value", 0))
            require(0 <= v < 2**63, "计数器异常")
            values.setdefault(match[1], {})[match[2]] = v
    period = now()[:7]
    roster = deployed()
    with closing(connect()) as db, db:
        periods(db, period, roster)
        for name, item in values.items():
            if name not in roster:
                continue  # Xray retains counters for removed users until restart.
            old = db.execute("SELECT * FROM counters WHERE name=?", (name,)).fetchone()
            prev = (old["up"], old["down"]) if old and old["instance"] == generation else (0, 0)
            current = (item.get("uplink", prev[0]), item.get("downlink", prev[1]))
            if old and old["instance"] == generation and current == prev:
                continue
            up, down = (v - p if v >= p else v for v, p in zip(current, prev))
            db.execute("UPDATE months SET up=up+?, down=down+? WHERE name=? AND period=?",
                       (up, down, name, period))
            db.execute("INSERT OR REPLACE INTO counters VALUES(?,?,?,?)",
                       (name, generation, *current))


def live():
    users = api("inbounduser", TAG).get("users") or []
    emails = {u["email"] for u in users}
    require("_selftest@reality" in emails, "Xray 入站标识异常，停止动态操作")
    return emails


def reconcile(config):
    inbound = config["inbounds"][0]
    clients = inbound["settings"]["clients"]
    desired = {u["email"] for u in clients}
    actual = live()
    if actual == desired:
        return
    if actual - desired:
        api("rmu", TAG, *sorted(actual - desired))
    if desired - actual:
        add = [u for u in clients if u["email"] not in actual]
        api("adu", "stdin:", payload={"inbounds": [{
            "tag": "reality-in", "protocol": "vless", "port": inbound["port"],
            "settings": {"decryption": "none", "clients": add}}]})
    require(live() == desired, "Xray 用户未完全同步，监控服务将在下一轮重试")


def change(cmd, name, value=None):
    stamp = now()
    period = stamp[:7]
    with closing(connect()) as db, db:
        if cmd == "add":
            require(not db.execute("SELECT 1 FROM accounts WHERE name=?", (name,)).fetchone(),
                    "该代号有历史账本，请用新代号，避免混用历史")
            db.execute("INSERT INTO accounts(name,quota) VALUES(?,?)", (name, value))
        if cmd == "del":
            db.execute("DELETE FROM counters WHERE name=?", (name,))
            db.execute("INSERT INTO events VALUES(?,?,?,?)", (stamp, name, cmd, None))
            return
        periods(db, period, [name])
        r = rows(db, period).get(name)
        require(r, "用户账本不存在")
        key = (name, period)
        if cmd == "quota":
            db.execute("UPDATE accounts SET quota=? WHERE name=?", (value, name))
            db.execute("UPDATE months SET base=? WHERE name=? AND period=?", (value, *key))
        elif cmd == "topup":
            require(r["base"] is not None, "不限流量的用户无需追加")
            require(r["bonus"] + value <= LIMIT, "本月累计追加过大")
            # Only an explicit reset can waive usage. Top-ups never erase overruns.
            db.execute("UPDATE months SET bonus=bonus+? WHERE name=? AND period=?", (value, *key))
        elif cmd == "reset":
            db.execute("UPDATE months SET waived=up+down WHERE name=? AND period=?", key)
        elif cmd in ("disable", "enable"):
            db.execute("UPDATE accounts SET paused=? WHERE name=?", (cmd == "disable", name))
        db.execute("INSERT INTO events VALUES(?,?,?,?)", (stamp, name, cmd, value))


def undo_add(name):
    with closing(connect()) as db, db:
        for table in ("months", "events", "accounts"):
            db.execute(f"DELETE FROM {table} WHERE name=?", (name,))


def report(cmd, names):
    period = now()[:7]
    with closing(connect()) as db, db:
        periods(db, period)
        current = rows(db, period)
        print(period, "北京时间自然月，1 GB = 10⁹ 字节")
        if cmd == "history":
            name, = names
            print("月份 | 月额度 | 追加 | 上传 | 下载 | 重置抵扣 | 剩余")
            for r in db.execute("SELECT * FROM months WHERE name=? ORDER BY period DESC", (name,)):
                print(r["period"], *(size(r[k]) for k in ("base","bonus","up","down","waived")),
                      size(remaining(r)), sep=" | ")
            for e in db.execute("SELECT * FROM events WHERE name=? ORDER BY rowid DESC", (name,)):
                print(e["time"], e["action"], size(e["amount"]) if e["action"] in
                      ("add", "quota", "topup") else "")
            return
        print("用户 | 月额度 | 追加 | 上传 | 下载 | 实际用量 | 剩余 | 状态")
        total = 0
        for name in sorted(names):
            r = current[name]
            used = r["up"] + r["down"]
            total += used
            print(name, *(size(r[k]) for k in ("base","bonus","up","down")),
                  size(used), size(remaining(r)), status(r), sep=" | ")
            if cmd == "info":
                lifetime = db.execute("SELECT SUM(up+down) FROM months WHERE name=?", (name,)).fetchone()[0]
                print("本月计费用量", size(used-r["waived"]), "累计实际用量", size(lifetime))
                if r["base"] is not None:
                    print("超出额度", size(max(0, used-r["waived"]-r["base"]-r["bonus"])))
        if cmd == "users":
            print("当前正式用户", len(names), "本月实际用量合计", size(total))


def export(dest):
    with closing(connect()) as src, closing(sqlite3.connect(dest)) as out:
        src.backup(out)


def import_new(source):
    require(not DB.exists() and not MARK.exists(), "已有账本，禁止覆盖")
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
        require(src.execute("PRAGMA user_version").fetchone()[0] == 1 and
                src.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "账本备份异常")
        with closing(connect(True)) as out:
            src.backup(out)
            with out:
                out.execute("DELETE FROM counters")
    MARK.write_text("1\n")
