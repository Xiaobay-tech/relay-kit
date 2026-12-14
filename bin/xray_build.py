"""Identify pinned Xray builds. A build match is not an end-to-end test."""
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

BINARY = Path("/usr/local/bin/xray")
VERSION = "26.11.9"
DISCONNECT = "760df396ed580adedde39b63721a9506c79414a4"
STABLE = "676eaf6"
PINS = {"disconnect": DISCONNECT, "stable": STABLE}


def parse_version(output):
    line = output.splitlines()[0] if output else ""
    m = re.fullmatch(r"Xray (\d+\.\d+\.\d+) \([^)]*\) ([A-Za-z0-9._+-]{1,64}) \([^)]*\)", line)
    if not m:
        raise ValueError("无法解析 Xray 构建信息")
    version, commit = m.groups()
    variant = next((v for v, pin in PINS.items() if version == VERSION and commit == pin), None)
    return version, commit, variant


def installed(path=BINARY):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid or info.st_mode & 0o022:
        raise ValueError("Xray 文件属主或权限异常")
    output = subprocess.check_output(
        [str(path), "version"], cwd="/", user="nobody", group="nogroup", extra_groups=[],
        env={"PATH": "/usr/bin:/bin"}, text=True, timeout=6, stderr=subprocess.DEVNULL)
    if not os.path.samestat(info, path.lstat()):
        raise ValueError("读取期间文件已更换")
    return parse_version(output)


def main_pid():
    pid = int(subprocess.check_output(
        ["/usr/bin/systemctl", "show", "xray.service", "-p", "MainPID", "--value"],
        timeout=5, stderr=subprocess.DEVNULL))
    if pid <= 1:
        raise ValueError("Xray 未运行")
    return pid


def running():
    pid = main_pid()
    proc = Path("/proc") / str(pid)
    executable = (proc / "exe").stat()
    if not os.path.samestat(executable, BINARY.lstat()):
        raise ValueError("运行进程与磁盘程序不一致")
    version, commit, variant = installed()
    flags = dict(item.split(b"=", 1) for item in (proc / "environ").read_bytes().split(b"\0")
                 if b"=" in item)
    splice = flags.get(b"xray.buf.splice", flags.get(b"XRAY_BUF_SPLICE"))
    if (main_pid() != pid or not os.path.samestat(executable, (proc / "exe").stat())
            or not os.path.samestat(executable, BINARY.lstat())):
        raise ValueError("检查期间 Xray 已切换")
    return version, commit, variant, splice == b"disable"


def describe():
    try:
        version, commit, variant, realtime = running()
    except (OSError, ValueError, subprocess.SubprocessError):
        print("Xray 运行内核无法确认，请检查服务、进程与磁盘文件。强制断流能力未知")
        return None
    capability = {"disconnect": "支持", "stable": "不支持"}.get(variant, "未知")
    print("Xray 运行版本", version, "提交", commit)
    print("移除用户时中断已有连接", capability, "（按内核标识判断）")
    print("实时计量所需的 splice 禁用设置", "已生效" if realtime else "未确认")
    return variant, realtime


if __name__ == "__main__":
    if sys.argv[1:] == ["--revision"]:
        print(DISCONNECT)
    elif len(sys.argv) == 3 and sys.argv[1] == "--running" and sys.argv[2] in PINS:
        if describe() != (sys.argv[2], True):
            sys.exit("运行中的内核或实时计量设置不符")
    elif len(sys.argv) in (3, 4) and sys.argv[1] == "--check" and sys.argv[2] in PINS:
        path = Path(sys.argv[3]) if len(sys.argv) == 4 else BINARY
        if installed(path)[2] != sys.argv[2]:
            sys.exit("Xray 版本或提交号与计划不符")
    else:
        sys.exit("需要 --revision 或 --check disconnect|stable [文件] 或 --running disconnect|stable")
