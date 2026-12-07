#!/usr/bin/env python3
"""幂等应用 Droidspaces 的 GKI kABI 预留槽补丁到 LOS 5.4.302 源码树。

为什么要动结构体:
  CONFIG_SYSVIPC / CONFIG_POSIX_MQUEUE 会把 sysvsem/sysvshm 插到 task_struct 前面、
  mq_bytes 插到 user_struct 中间,导致其它成员偏移整体后移。vendor .ko 里的访问偏移
  是按 stock(这些选项关闭)编译的,偏移一变就会读到垃圾数据 —— CRC 未必报警,但必崩。
  补丁把新字段塞进 Android 已经预留的 ANDROID_KABI_RESERVE 槽,开与不开都保持
  结构体总大小和其它成员偏移逐字节不变。

sched.h 直接用上游补丁(三种预留槽变体),user.h 上游补丁的第二段在本树套不上
(本树 user_struct 末尾没有 ANDROID_OEM_DATA_ARRAY),所以这里按本树布局自己写。

用法: apply_kabi_patches.py <src_dir> [--variant 6_7_8|3_4_5|1_2_3] [--check]
"""
import argparse
import re
import subprocess
import sys

SYSV_FIELD_BLOCK = """#ifdef CONFIG_SYSVIPC
	struct sysv_sem			sysvsem;
	struct sysv_shm			sysvshm;
#endif"""

SYSV_FIELD_BLOCK_PATCHED = """#ifdef CONFIG_SYSVIPC
	// struct sysv_sem			sysvsem;
	// struct sysv_shm			sysvshm;
#endif"""


def sched_uses(n):
    return ("ANDROID_KABI_RESERVE(%d);\n" % n), (
        "#ifdef CONFIG_SYSVIPC\n"
        "\tANDROID_KABI_USE(%d, struct sysv_sem sysvsem);\n"
        "\t_ANDROID_KABI_REPLACE(ANDROID_KABI_RESERVE(%d); ANDROID_KABI_RESERVE(%d), struct sysv_shm sysvshm);\n"
        "#else\n"
        "\tANDROID_KABI_RESERVE(%d);\n"
        "\tANDROID_KABI_RESERVE(%d);\n"
        "\tANDROID_KABI_RESERVE(%d);\n"
        "#endif\n") % (n, n + 1, n + 2, n, n + 1, n + 2)


def patch_sched(path, variant, check):
    txt = open(path, encoding="utf8", errors="replace").read()
    if "ANDROID_KABI_USE(" in txt and "struct sysv_sem sysvsem" in txt:
        print("  sched.h: 已打过(SYSVIPC 走预留槽)")
        return True
    n = int(variant.split("_")[0])
    a, b = sched_uses(n)
    if SYSV_FIELD_BLOCK not in txt:
        print(f"  sched.h: 找不到 sysvsem/sysvshm 原字段块, 需人工确认", file=sys.stderr)
        return False
    if a not in txt:
        print(f"  sched.h: 没有 ANDROID_KABI_RESERVE({n}) 三连槽, 换 --variant", file=sys.stderr)
        return False
    if check:
        print("  sched.h: 可套用(未修改)")
        return True
    txt = txt.replace(SYSV_FIELD_BLOCK, SYSV_FIELD_BLOCK_PATCHED, 1).replace(a, b, 1)
    open(path, "w", encoding="utf8").write(txt)
    print(f"  sched.h: 已用预留槽 {variant}")
    return True


def patch_user(path, check):
    txt = open(path, encoding="utf8", errors="replace").read()
    if "ANDROID_KABI_USE(1, unsigned long mq_bytes)" in txt:
        print("  sched/user.h: 已打过(POSIX_MQUEUE 走预留槽)")
        return True
    txt2 = re.sub(r"^(\t)unsigned long mq_bytes;", r"\1//unsigned long mq_bytes;", txt, count=1, flags=re.M)
    old = "\tANDROID_KABI_RESERVE(1);\n\tANDROID_KABI_RESERVE(2);\n"
    new = ("#if defined(CONFIG_POSIX_MQUEUE)\n"
           "\tANDROID_KABI_USE(1, unsigned long mq_bytes);\n"
           "\tANDROID_KABI_RESERVE(2);\n"
           "#else\n"
           "\tANDROID_KABI_RESERVE(1);\n"
           "\tANDROID_KABI_RESERVE(2);\n"
           "#endif\n")
    if txt2.count(old) != 1:
        print(f"  sched/user.h: 预留槽块出现 {txt2.count(old)} 次(期望 1), 需人工确认", file=sys.stderr)
        return False
    if check:
        print("  sched/user.h: 可套用(未修改)")
        return True
    open(path, "w", encoding="utf8").write(txt2.replace(old, new, 1))
    print("  sched/user.h: mq_bytes -> ANDROID_KABI_USE(1)")
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--variant", default="6_7_8")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    ok1 = patch_sched(f"{a.src}/include/linux/sched.h", a.variant, a.check)
    ok2 = patch_user(f"{a.src}/include/linux/sched/user.h", a.check)
    sys.exit(0 if (ok1 and ok2) else 1)


if __name__ == "__main__":
    main()
