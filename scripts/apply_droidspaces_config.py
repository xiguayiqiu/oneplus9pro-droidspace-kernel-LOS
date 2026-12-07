#!/usr/bin/env python3
"""在 LOS ROM 的真实内核配置(config/los_stock_ikconfig)上启用 Droidspaces 所需选项。

只改白名单里的项,其它一律原样保留 —— 这是保持 vendor 模块 CRC 兼容的前提。

用法:
  apply_droidspaces_config.py <in.config> <out.config> <change.log>
"""
import re
import sys

# Droidspaces 官方 GKI(5.4+) 清单 —— 除这些以外一律不开,多开会漂 CRC
# https://github.com/ravindu644/Droidspaces-OSS/Documentation/Kernel-Configuration.md
MUST = [
    "CONFIG_SYSVIPC",                 # 必须配套 patches/upstream-gki/001.*.patch
    "CONFIG_POSIX_MQUEUE",            # 必须配套 patches/upstream-gki/002.*.patch
    "CONFIG_IPC_NS",                  # SYSVIPC/POSIX_MQUEUE 打开后由 NAMESPACES 自动选中
    "CONFIG_PID_NS",
    "CONFIG_DEVTMPFS",
    "CONFIG_NETFILTER_XT_MATCH_ADDRTYPE",
]
# 推荐项:容器网络 / 沙箱 / UFW / fail2ban / NixOS
RECOMMENDED = [
    "CONFIG_USER_NS",                 # Docker 的 unsafe procfs / 沙箱
    "CONFIG_IP6_NF_NAT",
    "CONFIG_IP6_NF_TARGET_MASQUERADE",
    "CONFIG_MACVLAN",
    "CONFIG_IP_NF_TARGET_REJECT",
    "CONFIG_IP6_NF_TARGET_REJECT",
    "CONFIG_NETFILTER_XT_TARGET_LOG",
    "CONFIG_NETFILTER_XT_MATCH_RECENT",
    "CONFIG_IP_SET",
    "CONFIG_IP_SET_HASH_IP",
    "CONFIG_IP_SET_HASH_NET",
    "CONFIG_NETFILTER_XT_SET",
    "CONFIG_TMPFS_POSIX_ACL",
    "CONFIG_TMPFS_XATTR",
]
# 会破坏 KMI 且无补丁可用,强制保持关闭
FORBIDDEN = [
    "CONFIG_CFS_BANDWIDTH",
    "CONFIG_CGROUP_PIDS",
]


def set_value(lines, name, value):
    """把 name 设为 value(=y 或 not set)。返回 (lines, 原值描述)。"""
    pat_set = re.compile(rf"^{re.escape(name)}=.*$")
    pat_unset = re.compile(rf"^# {re.escape(name)} is not set$")
    old = "<absent>"
    out = []
    found = False
    for ln in lines:
        if pat_set.match(ln):
            found, old = True, ln.split("=", 1)[1]
            out.append(f"{name}={value}" if value != "not set" else f"# {name} is not set")
        elif pat_unset.match(ln):
            found, old = True, "not set"
            out.append(f"{name}={value}" if value != "not set" else f"# {name} is not set")
        else:
            out.append(ln)
    if not found:
        out.append(f"{name}={value}" if value != "not set" else f"# {name} is not set")
    return out, old


def main():
    if len(sys.argv) != 4:
        print(__doc__)
        sys.exit(2)
    src, dst, log = sys.argv[1:4]
    lines = [l.rstrip("\r\n") for l in open(src, encoding="utf8", errors="replace")]

    changes = []
    for name in MUST + RECOMMENDED:
        lines, old = set_value(lines, name, "y")
        changes.append(("MUST" if name in MUST else "RECOMMENDED", name, old, "y"))
    for name in FORBIDDEN:
        if any(re.match(rf"^{re.escape(name)}=", l) for l in lines):
            lines, old = set_value(lines, name, "not set")
            changes.append(("FORBIDDEN", name, old, "forced not set"))
        else:
            changes.append(("FORBIDDEN", name, "not set", "not set (kept)"))

    open(dst, "w", encoding="utf8").write("\n".join(lines) + "\n")
    with open(log, "w", encoding="utf8") as f:
        f.write("category\toption\told\tnew\n")
        for c in changes:
            f.write("\t".join(c) + "\n")

    touched = [c for c in changes if c[2] != c[3].split(" ")[0] and c[0] != "FORBIDDEN"]
    print(f"生成 {dst}: 白名单 {len(changes)} 项,其中实际改动 {len(touched)} 项 (明细 {log})")
    for c in touched:
        print(f"  {c[0]:12s} {c[1]:38s} {c[2]:10s} -> {c[3]}")


if __name__ == "__main__":
    main()
