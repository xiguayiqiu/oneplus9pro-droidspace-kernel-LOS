#!/usr/bin/env python3
"""从 Android boot.img / vendor_boot.img 里取出内核内置的 IKCONFIG 配置。

这是「ROM 到底用什么 config 编的」的唯一可靠来源(比 defconfig 片段拼接更准)。

用法:
  extract_boot_config.py <boot.img> [-o <out.config>] [--dump-kernel <path>]
"""
import argparse
import struct
import sys
import zlib


def parse_boot(data):
    if data[:8] != b"ANDROID!":
        sys.exit("非 Android boot 镜像")
    kernel_size = struct.unpack_from("<I", data, 8)[0]
    page_size = struct.unpack_from("<I", data, 12)[0]
    # 一加/LOS 的 header 变体: offset 12 存的是 ramdisk 长度量级的小值,
    # 真正的 pagesize 恒为 4096, kernel 恒从 0x1000 起。
    if not (1024 <= page_size <= 1048576 and (page_size & (page_size - 1)) == 0):
        page_size = 4096
    if data[page_size + 56:page_size + 60] != b"ARM\x64":
        page_size = 4096
    return page_size, kernel_size


def ikconfig(data):
    s = data.find(b"IKCFG_ST")
    e = data.find(b"IKCFG_ED")
    if s < 0 or e < 0 or e <= s:
        return None
    body = data[s + 8:e]
    for wbits in (31, 16 + zlib.MAX_WBITS, -15):
        try:
            out = zlib.decompressobj(wbits).decompress(body.lstrip(b"\x00"))
            if len(out) > 1000 and b"CONFIG_" in out[:2000]:
                return out
        except zlib.error:
            continue
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("boot")
    ap.add_argument("-o", "--out", default="")
    ap.add_argument("--dump-kernel", default="")
    a = ap.parse_args()

    data = open(a.boot, "rb").read()
    ps, ks = parse_boot(data)
    kern = data[ps:ps + ks]
    print(f"boot: page={ps} kernel_size={ks} ({len(data)} bytes 分区镜像)")
    if kern[56:60] != b"ARM\x64":
        print("  警告: kernel 起点未对上 ARM64 Image magic, 用全文件扫描兜底")
        kern = data
    if a.dump_kernel:
        open(a.dump_kernel, "wb").write(kern)
        print(f"  kernel -> {a.dump_kernel}")
    cfg = ikconfig(kern)
    if cfg is None:
        sys.exit("未找到 IKCONFIG (内核可能未开 CONFIG_IKCONFIG)")
    out = a.out or "boot_ikconfig"
    open(out, "wb").write(cfg)
    head = cfg.split(b"\n")[2].decode("utf8", "replace")
    print(f"  config -> {out} ({len(cfg)} bytes)  {head}")


if __name__ == "__main__":
    main()
