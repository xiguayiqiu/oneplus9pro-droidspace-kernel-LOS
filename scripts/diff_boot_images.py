#!/usr/bin/env python3
"""逐 section 比对两个 boot 镜像,确认「只有 kernel 变了」。

用法: diff_boot_images.py <orig.img> <new.img>
"""
import hashlib
import struct
import sys

PAGE = 4096


def sha(b):
    return hashlib.sha256(b).hexdigest()


def layout(d):
    ks = struct.unpack_from("<I", d, 8)[0]
    kend = (PAGE + ks + PAGE - 1) // PAGE * PAGE
    avb = d.find(b"AVB0", kend)
    foot = d.rfind(b"AVBf")
    return ks, kend, avb, foot


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    a, b = (open(p, "rb").read() for p in sys.argv[1:3])
    print(f"大小: {len(a)} vs {len(b)}  {'一致' if len(a) == len(b) else '不同!'}")
    ka, ra, va, fa = layout(a)
    kb, rb, vb, fb = layout(b)
    print(f"kernel_size : {ka} -> {kb}")
    print(f"AVB0 偏移   : {va} -> {vb}   footer: {fa} -> {fb}")
    print(f"整镜像 sha  : {sha(a)[:16]} -> {sha(b)[:16]}")

    # header 页
    ha, hb = a[:PAGE], b[:PAGE]
    dh = sum(1 for x, y in zip(ha, hb) if x != y)
    print(f"\nheader 页(4KB)字节差异: {dh} 处" + ("  <-- 异常,应只有 kernel_size 4 字节" if dh > 4 else ""))
    if dh:
        for i in range(0, PAGE):
            if ha[i] != hb[i]:
                print(f"   @{i:#06x}: {ha[i]:02x} -> {hb[i]:02x}")

    ka_ = a[PAGE:PAGE + ka]
    kb_ = b[PAGE:PAGE + kb]
    print(f"kernel 区: {sha(ka_)[:16]} -> {sha(kb_)[:16]}  "
          f"{'(不同,预期)' if ka_ != kb_ else '(相同!)'}")

    ta, tb = a[ra:va], b[rb:vb]
    print(f"kernel 之后的全部 section(ramdisk 等, {len(ta)}/{len(tb)} 字节): "
          f"{'逐字节一致 OK' if ta == tb else '有差异 <-- 需检查'}")
    fa_, fb_ = a[va:va + 2432], b[vb:vb + 2432]
    print(f"AVB0 块(2432B): {'一致(哈希已失效,须配禁用校验的 vbmeta)' if fa_ == fb_ else '不同'}")
    print(f"footer 块: {'一致' if a[fa:fa+64] == b[fb:fb+64] else '已改写偏移指向(正常)'}")
    same = ta == tb and fa_ == fb_ and sum(1 for x, y in zip(ha, hb) if x != y) <= 4
    print("\n结论:", "只替换了 kernel,其余未动" if same else "存在预期外改动,别刷")
    sys.exit(0 if same else 1)


if __name__ == "__main__":
    main()
