#!/usr/bin/env python3
"""按 Droidspaces 官方 GKI 清单核对一个内核配置(设备的 /proc/config.gz 或 .config)。

用法:
  check_running_config.py <config.gz|config> [--json]

来源: https://github.com/ravindu644/Droidspaces-OSS Documentation/Kernel-Configuration.md
     (GKI kernels 5.4+ 一节, 2026-12 取)
"""
import gzip
import io
import re
import sys

MUST = {
    "CONFIG_SYSVIPC": "容器 SysV IPC/共享内存",
    "CONFIG_POSIX_MQUEUE": "POSIX 消息队列",
    "CONFIG_IPC_NS": "IPC namespace",
    "CONFIG_PID_NS": "PID namespace(init 当 PID 1 的前提)",
    "CONFIG_DEVTMPFS": "硬件访问模式下的 /dev",
    "CONFIG_NETFILTER_XT_MATCH_ADDRTYPE": "NAT 规则",
    "CONFIG_NAMESPACES": "namespace 总开关",
    "CONFIG_UTS_NS": "hostname namespace",
    "CONFIG_NET_NS": "网络 namespace",
    "CONFIG_SECCOMP": "系统调用过滤",
    "CONFIG_SECCOMP_FILTER": "Droidspaces 的 syscall filter",
    "CONFIG_CGROUPS": "cgroup",
    "CONFIG_OVERLAY_FS": "易失(volatile)模式",
    "CONFIG_BLK_DEV_LOOP": "稀疏镜像容器挂载",
    "CONFIG_EXT4_FS": "容器镜像文件系统",
    "CONFIG_MEMCG": "内存限制",
    "CONFIG_CPUSETS": "绑核",
    "CONFIG_CGROUP_CPUACCT": "CPU 用量统计",
}
RECOMMENDED = {
    "CONFIG_USER_NS": "沙箱/ Docker unsafe procfs",
    "CONFIG_MACVLAN": "macvlan 网络模式",
    "CONFIG_IP6_NF_NAT": "NAT66",
    "CONFIG_IP6_NF_TARGET_MASQUERADE": "NAT66",
    "CONFIG_IP_NF_TARGET_REJECT": "UFW",
    "CONFIG_IP6_NF_TARGET_REJECT": "UFW",
    "CONFIG_NETFILTER_XT_TARGET_LOG": "UFW",
    "CONFIG_NETFILTER_XT_MATCH_RECENT": "UFW",
    "CONFIG_IP_SET": "fail2ban",
    "CONFIG_IP_SET_HASH_IP": "fail2ban",
    "CONFIG_IP_SET_HASH_NET": "fail2ban",
    "CONFIG_NETFILTER_XT_SET": "fail2ban",
    "CONFIG_TMPFS_POSIX_ACL": "NixOS",
    "CONFIG_TMPFS_XATTR": "NixOS",
    "CONFIG_VETH": "容器 veth",
    "CONFIG_BRIDGE": "NAT/网关模式",
    "CONFIG_FUSE_FS": "容器内 FUSE",
    "CONFIG_TUN": "容器内 VPN",
}
# GKI 上开不起:改结构体大小 -> 上千符号 CRC 漂移 -> 厂商模块拒载(官方明确禁止)
FORBIDDEN = {
    "CONFIG_CFS_BANDWIDTH": "--cpus 限制;需重编全部模块才敢开",
    "CONFIG_CGROUP_PIDS": "--pids-limit;同上",
}


def load(path):
    raw = open(path, "rb").read()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    txt = raw.decode("utf8", "replace")
    d = {}
    for line in txt.splitlines():
        m = re.match(r"^(CONFIG_[A-Za-z0-9_]+)=(.*)$", line)
        if m:
            d[m.group(1)] = m.group(2).strip('"')
            continue
        m = re.match(r"^# (CONFIG_[A-Za-z0-9_]+) is not set$", line)
        if m:
            d[m.group(1)] = "n"
    return d


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    c = load(sys.argv[1])
    print(f"配置来源: {sys.argv[1]}  (共 {len(c)} 项)")
    bad = 0
    for name, group in (("MUST HAVE", MUST), ("RECOMMENDED", RECOMMENDED)):
        miss = [(k, c.get(k, "<absent>"), v) for k, v in group.items() if c.get(k) not in ("y", "m")]
        okn = len(group) - len(miss)
        print(f"\n[{name}] {okn}/{len(group)} 满足")
        for k, got, why in miss:
            print(f"   MISSING  {k:34s} = {got:9s}  ({why})")
        bad += len(miss) if name == "MUST HAVE" else 0
    on_forbidden = [(k, c.get(k)) for k, v in FORBIDDEN.items() if c.get(k) in ("y", "m")]
    print(f"\n[FORBIDDEN on GKI] {'发现 ' + str(len(on_forbidden)) + ' 项被打开!' if on_forbidden else '0 项,符合预期'}")
    for k, got in on_forbidden:
        print(f"   DANGER   {k} = {got}  ({FORBIDDEN[k]})")
    rel = c.get("CONFIG_LOCALVERSION")
    print(f"\n[KMI 线索] CONFIG_LOCALVERSION={rel!r} "
          f"AUTO={c.get('CONFIG_LOCALVERSION_AUTO')} MODVERSIONS={c.get('CONFIG_MODVERSIONS')} "
          f"MODULE_SIG={c.get('CONFIG_MODULE_SIG')}")
    sys.exit(1 if (bad or on_forbidden) else 0)


if __name__ == "__main__":
    main()
