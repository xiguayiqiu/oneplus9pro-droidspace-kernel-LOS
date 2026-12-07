#!/usr/bin/env python3
"""从 ROM 的 vendor_boot.img / boot.img 提取 vendor 模块的符号 CRC 与 vermagic,
生成 kABI 校验基准 (symbol<TAB>crc) 和模块清单。

用法:
  extract_module_crcs.py <vendor_boot.img> [--boot <boot.img>] -o <out_prefix>

产出:
  <out_prefix>_crcs.tsv      symbol<TAB>crc          (所有 .ko 引用的内核符号 CRC 基准)
  <out_prefix>_modules.tsv   module<TAB>vermagic<TAB>srcversion
  <out_prefix>_ramdisk.cpio  解出的 vendor ramdisk (便于复看)

实现: vendor_boot(v3) 的 vendor_ramdisk 是页对齐的 LZ4(legacy/block) 流,
里面是 newc cpio, 含 first-stage 需要加载的 .ko。
"""
import os
import struct
import subprocess
import sys
import tempfile
import zlib


def find_lz4_cpio(data, page=4096, limit=16):
    """从页对齐偏移起尝试 lz4 解压, 返回解压后 cpio 数据。"""
    for off in range(page, min(len(data), limit * page), page):
        blob = data[off:off + 48 * 1024 * 1024]
        out = subprocess.run(["lz4", "-dc"], input=blob, capture_output=True)
        # lz4 对尾部填充/截断会返回非 0,但 stdout 已是完整 cpio,以内容为准
        if out.stdout[:6] == b"070701":
            return out.stdout
    return None


def cpio_entries(blob):
    """遍历 newc cpio, yield (name, content)。"""
    p = 0
    while p + 110 <= len(blob):
        if blob[p:p + 6] != b"070701":
            return
        fld = lambda i: int(blob[p + 6 + i * 8:p + 6 + (i + 1) * 8], 16)
        filesize, namesize = fld(6), fld(11)
        name = blob[p + 110:p + 110 + namesize - 1].decode("utf8", "replace")
        data_off = p + 110 + namesize
        data_off = (data_off + 3) & ~3
        content = blob[data_off:data_off + filesize]
        p = (data_off + filesize + 3) & ~3
        if name == "TRAILER!!!":
            return
        yield name.lstrip("./"), content


def elf_sections(ko):
    """极简 ELF64 小节表解析: 返回 {name: (offset, size)}。"""
    if ko[:4] != b"\x7fELF":
        return {}
    shoff = struct.unpack_from("<Q", ko, 0x28)[0]
    shentsize = struct.unpack_from("<H", ko, 0x3a)[0]
    shnum = struct.unpack_from("<H", ko, 0x3c)[0]
    shstrndx = struct.unpack_from("<H", ko, 0x3e)[0]

    def sh(i):
        o = shoff + i * shentsize
        nm, typ = struct.unpack_from("<II", ko, o)
        off, size = struct.unpack_from("<QQ", ko, o + 24)
        return nm, typ, off, size

    strtab = sh(shstrndx)[2]
    out = {}
    for i in range(shnum):
        nm, typ, off, size = sh(i)
        end = ko.index(b"\x00", strtab + nm)
        out[ko[strtab + nm:end].decode("ascii", "replace")] = (off, size)
    return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    out_prefix = "los"
    boot_img = None
    if "-o" in sys.argv:
        out_prefix = sys.argv[sys.argv.index("-o") + 1]
        args = [a for a in args if a not in (out_prefix,)]
    if "--boot" in sys.argv:
        boot_img = sys.argv[sys.argv.index("--boot") + 1]

    vboot = args[0]
    data = open(vboot, "rb").read()
    cpio = find_lz4_cpio(data)
    if cpio is None:
        print("无法从 vendor_boot 解出 cpio (LZ4)", file=sys.stderr)
        sys.exit(1)
    open(out_prefix + "_ramdisk.cpio", "wb").write(cpio)

    crcs, mods, vermagics, exports = {}, {}, set(), set()
    for name, content in cpio_entries(cpio):
        if not name.endswith(".ko"):
            continue
        mods[name] = {"vermagic": "", "srcversion": ""}
        secs = elf_sections(content)
        # 模块之间互相导出的符号:这些不该出现在内核 Module.symvers 里
        if "__ksymtab_strings" in secs:
            o, s = secs["__ksymtab_strings"]
            for sname in content[o:o + s].split(b"\x00"):
                if sname:
                    exports.add(sname.decode("ascii", "replace"))
        if ".modinfo" in secs:
            o, s = secs[".modinfo"]
            for kv in content[o:o + s].split(b"\x00"):
                if b"=" in kv:
                    k, v = kv.split(b"=", 1)
                    if k in (b"vermagic", b"srcversion"):
                        mods[name][k.decode()] = v.decode("ascii", "replace")
                        if k == b"vermagic":
                            vermagics.add(v.decode("ascii", "replace"))
        if "__versions" in secs:
            o, s = secs["__versions"]
            # struct modversion_info { unsigned long crc; char name[MODULE_NAME_LEN]; }
            # 本树 MODULE_NAME_LEN = MAX_PARAM_PREFIX_LEN = 64 - sizeof(long) = 56 -> 步长 64
            stride = 64
            n = s // stride
            for i in range(n):
                base = o + i * stride
                crc = struct.unpack_from("<Q", content, base)[0] & 0xFFFFFFFF
                end = content.index(b"\x00", base + 8)
                sym = content[base + 8:end].decode("ascii", "replace")
                if sym and all(32 <= ord(c) < 127 for c in sym):
                    crcs.setdefault(sym, format(crc, "08x"))

    with open(out_prefix + "_crcs.tsv", "w") as f:
        f.write("symbol\tcrc\n")
        for k in sorted(crcs):
            f.write(f"{k}\t{crcs[k]}\n")
    with open(out_prefix + "_modules.tsv", "w") as f:
        f.write("module\tvermagic\tsrcversion\n")
        for k in sorted(mods):
            f.write(f"{k}\t{mods[k]['vermagic']}\t{mods[k]['srcversion']}\n")

    with open(out_prefix + "_exports.tsv", "w") as f:
        f.write("symbol\n")
        for s in sorted(exports):
            f.write(s + "\n")
    print(f"模块数: {len(mods)}   引用的内核符号数: {len(crcs)}   模块间自导出: {len(exports)}")
    print("vermagic 取值:")
    for v in sorted(vermagics):
        print("  ", v)
    print(f"基准 -> {out_prefix}_crcs.tsv, {out_prefix}_modules.tsv")


if __name__ == "__main__":
    main()
