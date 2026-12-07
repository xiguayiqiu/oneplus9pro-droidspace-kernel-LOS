#!/usr/bin/env python3
"""只替换 kernel 的 LOS/OOS boot 镜像重打包(保留 ramdisk 与其它 section 字节不变)。

布局(实测 lemonadep LOS 24.0 与 OOS14 的 boot 分区 dump 一致):
  0x0000  android boot header (kernel_size 在 offset 8, page_size 恒 4096)
  0x1000  kernel (ARM64 Image, ARM\\x64 magic 在 +56)
  align   ramdisk / 其它 section (LZ4)
  ...     AVB0 认证结构(footer 里 header_offset 指向它)
  末尾-64 AVBf footer
新 kernel 更大时后面的 section 整体后移,并改写 footer 的
original_image_size / header_offset;AVB 哈希必然失效,刷入时须配
--disable-verity --disable-verification 的 vbmeta(无 OEM 私钥无法重签)。

用法: repack_boot.py <original_boot.img> <new_Image> <out.img>
                      [--expect-release <uname -r>] [--force]
--expect-release 会核对模板里的 kernel 就是该版本(同一 KMI),对不上直接拒绝,
避免又刷出一个 vermagic 不符、vendor 模块全拒载的卡首屏镜像。
"""
import struct
import sys

PAGE = 4096
AVB_BLOCK = 2432


def align(n, a=PAGE):
    return (n + a - 1) // a * a


def main():
    argv = [a for a in sys.argv[1:] if not a.startswith("--")]
    force = "--force" in sys.argv
    expect = None
    if "--expect-release" in sys.argv:
        expect = sys.argv[sys.argv.index("--expect-release") + 1]
        argv.remove(expect)
    argv = [a for a in argv if a != "--expect-release"]
    if len(argv) != 3:
        print(__doc__)
        sys.exit(2)
    src, kern_path, dst = argv
    orig = open(src, "rb").read()
    kern = open(kern_path, "rb").read()

    if orig[:8] != b"ANDROID!":
        sys.exit("非 Android boot 镜像")
    if kern[56:60] != b"ARM\x64":
        sys.exit("新 kernel 不是 ARM64 Image")

    # 防呆:模板里的 kernel 必须与候选内核同一 KMI,否则就是上次卡首屏那个坑
    if expect:
        old_ks0 = struct.unpack_from("<I", orig, 8)[0]
        region = orig[PAGE:PAGE + old_ks0]
        if region[:2] == b"\x1f\x8b" or region[:4] == b"\x02\x21\x4c\x18":
            print(f"提示: 模板里的 kernel 是压缩的, 无法核对 uname({expect}), 跳过该检查")
        elif expect.encode() not in region:
            print(f"错误: 模板 boot 里没有 {expect} 这个内核版本串 —— 它不是同一 KMI 的镜像。")
            print("      刷出去会因 vermagic 不符导致 vendor 模块全部拒载(卡首屏反复重启)。")
            print("      确认无误可加 --force 强过。")
            sys.exit(1 if not force else 0)
        else:
            print(f"模板 KMI 核对: 含 {expect} OK")

    old_ks = struct.unpack_from("<I", orig, 8)[0]
    old_kend = align(PAGE + old_ks)
    avb_off = orig.find(b"AVB0", old_kend)
    foot_off = orig.rfind(b"AVBf")
    if foot_off < 0:
        sys.exit("未找到 AVB footer(该 dump 可能不是整分区镜像)")
    foot = bytearray(orig[foot_off:foot_off + 64])
    old_img_size, old_hdr_off, hdr_size = struct.unpack_from(">QQQ", foot, 12)
    print(f"原镜像: kernel_size={old_ks} ramdisk@{old_kend} AVB0@{avb_off}"
          f" image_size={old_img_size} footer@{foot_off}")

    # AVB0 结构体本身
    avb_block = orig[avb_off:avb_off + (hdr_size or AVB_BLOCK)]
    # kernel 之后、AVB0 之前的全部 section(ramdisk 等),原样保留
    between = orig[old_kend:avb_off]

    head = bytearray(orig[:PAGE])
    struct.pack_into("<I", head, 8, len(kern))

    new_rd_off = align(PAGE + len(kern))
    out = bytearray(head)
    out += kern
    out += b"\x00" * (new_rd_off - (PAGE + len(kern)))
    out += between
    out += b"\x00" * (align(len(out)) - len(out))
    new_avb_off = len(out)
    out += avb_block

    # 改写 footer: original_image_size / header_offset / header_size
    foot = bytearray(orig[foot_off:foot_off + 64])
    struct.pack_into(">QQQ", foot, 12, new_avb_off, new_avb_off, len(avb_block))

    # 输出与原分区 dump 同大小
    body = out[:new_avb_off + len(avb_block)]
    body += b"\x00" * (len(orig) - 64 - len(body))
    body += bytes(foot)
    open(dst, "wb").write(body)

    # 自校验
    chk = open(dst, "rb").read()
    assert chk[PAGE:PAGE + len(kern)] == kern, "kernel 未正确写入"
    ro = align(PAGE + struct.unpack_from("<I", chk, 8)[0])
    assert chk[ro:ro + len(between)] == between, "ramdisk section 不一致"
    f2 = chk[-64:]
    i2, h2, s2 = struct.unpack_from(">QQQ", f2, 12)
    assert chk[h2:h2 + 4] == b"AVB0", "footer 指向错误"
    print(f"新镜像: kernel_size={len(kern)} ramdisk@{ro} AVB0@{h2} 总大小={len(chk)}")
    print(f"header 差异: kernel_size 字段 + footer({old_img_size}->{i2}, {old_hdr_off}->{h2})")
    print(f"输出: {dst}")
    print("提醒: AVB 哈希已失效,必须配禁用校验的 vbmeta 刷入,或用 Magisk patch 该镜像。")


if __name__ == "__main__":
    main()
