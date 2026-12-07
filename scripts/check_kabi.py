#!/usr/bin/env python3
"""kABI / KMI 校验:候选内核能否加载 ROM 自己的 vendor 模块。

用法:
  check_kabi.py <out/Module.symvers> <out/include/config/kernel.release>
                [--crcs config/los_crcs.tsv] [--ref config/los_stock_Module.symvers]

三道判定(全过才 PASS):
  1. uname 完全等于 ROM 模块 vermagic 里的 release —— 否则 vermagic 不等,
     内核直接以 -ENOEXEC 拒绝加载(src/kernel_src/kernel/module.c 的 same_magic)。
  2. ROM 模块 __versions 里的每个符号在本内核都存在且 CRC 一致。
  3. 若给了 --ref(纯 LOS config 的构建产物),与 ref 比不得有任何 CRC 漂移
     —— 漂移说明 Droidspaces 的 CONFIG 改动动了结构体布局,要用 KABI 补丁补回。

FAIL 一律不要刷入。
"""
import argparse
import os
import sys


def norm(c):
    c = c.strip().lower().removeprefix("0x")
    return c.zfill(8)


def load_symvers(path):
    t = {}
    for line in open(path, encoding="utf8", errors="replace"):
        p = line.rstrip("\n").split("\t")
        if len(p) >= 2:
            t[p[1]] = norm(p[0])
    return t


def load_crcs(path):
    t = {}
    with open(path, encoding="utf8") as f:
        next(f, None)
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) >= 2:
                t[p[0]] = norm(p[1])
    return t


def vermagic_release(path):
    """从 los_modules.tsv 取 ROM 模块要求的 release 串。"""
    with open(path, encoding="utf8") as f:
        next(f, None)
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) >= 2 and p[1]:
                return p[1].split(" ")[0]
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("symvers")
    ap.add_argument("release")
    ap.add_argument("--crcs", default="config/los_crcs.tsv")
    ap.add_argument("--ref", default="")
    ap.add_argument("--modules", default="config/los_modules.tsv")
    ap.add_argument("--exports", default="config/los_exports.tsv")
    a = ap.parse_args()

    kern = load_symvers(a.symvers)
    built_release = open(a.release).read().strip()
    ok = True

    want = vermagic_release(a.modules) if a.modules else None
    print(f"[1] uname: 本内核={built_release}")
    if want:
        print(f"    ROM 模块要求={want}")
        if want != built_release:
            print("    FAIL: vermagic 不一致,vendor 模块会被全部拒绝加载")
            ok = False
        else:
            print("    OK")

    ref_modules = load_crcs(a.crcs)
    self_exports = set()
    if os.path.exists(a.exports):
        with open(a.exports, encoding="utf8") as f:
            next(f, None)
            self_exports = {l.strip() for l in f if l.strip()}
    missing = [s for s in ref_modules if s not in kern]
    by_modules = [s for s in missing if s in self_exports]
    real_missing = [s for s in missing if s not in self_exports]
    drift = [(s, ref_modules[s], kern[s]) for s in ref_modules if s in kern and kern[s] != ref_modules[s]]
    print(f"\n[2] ROM 模块符号基准 {len(ref_modules)} 个: 缺失 {len(missing)}"
          f"(其中 {len(by_modules)} 个由其它 vendor .ko 自带,正常)  CRC 漂移 {len(drift)}")
    for s in real_missing[:20]:
        print(f"    MISSING(真缺)  {s}")
    for s, r, k in drift[:20]:
        print(f"    MISMATCH {s}: ROM={r} 本内核={k}")
    ml = kern.get("module_layout")
    print(f"    module_layout: ROM={ref_modules.get('module_layout')} 本内核={ml}")
    if real_missing or drift or ref_modules.get("module_layout") != ml:
        ok = False

    if a.ref:
        ref = load_symvers(a.ref)
        d2 = [(s, ref[s], kern[s]) for s in ref if s in kern and kern[s] != ref[s]]
        gone = [s for s in ref if s not in kern]
        print(f"\n[3] vs 纯 LOS 构建基线({len(ref)} 符号): CRC 漂移 {len(d2)}  导出消失 {len(gone)}")
        for s, r, k in d2[:30]:
            print(f"    DRIFT {s}: stock={r} droidspaces={k}")
        for s in gone[:20]:
            print(f"    GONE  {s}")
        if d2 or gone:
            ok = False

    print("\n" + "=" * 56)
    if ok:
        print("[PASS] uname 与 CRC 均与 ROM 一致,可先用 fastboot boot 临时启动验证。")
        sys.exit(0)
    print("[FAIL] 不满足 KMI 前提,不要刷入。")
    sys.exit(2)


if __name__ == "__main__":
    main()
