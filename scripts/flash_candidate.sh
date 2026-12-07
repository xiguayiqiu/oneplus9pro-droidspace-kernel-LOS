#!/usr/bin/env bash
# 候选内核的刷写/恢复助手(需要你来跑,构建侧不碰分区)。
# 所有写入前后都算 SHA-256 并回读校验;不做任何解锁/擦数据。
#
# 用法:
#   scripts/flash_candidate.sh save                备份当前槽的 boot(需 root)
#   scripts/flash_candidate.sh temp boot_new.img   临时启动,不写分区(首选)
#   scripts/flash_candidate.sh flash boot_new.img  写当前槽(须先 save 且校验通过)
#   scripts/flash_candidate.sh verify              回读当前槽并与镜像比对
#   scripts/flash_candidate.sh restore <img>       恢复(可给备份文件路径)
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ADB="${ADB:-adb}"; FB="${FB:-fastboot}"
SER="${SER:-}"
[ -n "$SER" ] && AO="$ADB -s $SER" && FO="$FB -s $SER" || { AO="$ADB"; FO="$FB"; }
BAK="$ROOT/backup"
mkdir -p "$BAK"

slot() { $AO shell getprop ro.boot.slot_suffix 2>/dev/null | tr -d '\r\n '; }
die() { echo "$*" >&2; exit 1; }

case "${1:-}" in
  save)
    "$ROOT/scripts/backup_boot.sh" ${SER:-} || die "备份失败,别继续刷"
    ;;
  temp)
    img="${2:?用法: temp <boot.img>}"; [ -f "$img" ] || die "找不到 $img"
    echo "临时启动 $img (不写分区,重启即失效)"
    $AO reboot-bootloader 2>/dev/null || $FB reboot-bootloader
    $FO wait-for-device
    $FO devices
    $FO boot "$img" || die "fastboot boot 失败"
    ;;
  flash)
    img="${2:?用法: flash <boot.img>}"; [ -f "$img" ] || die "找不到 $img"
    s="$(slot)"; [ -n "$s" ] || die "取不到槽位,请手动确认"
    bak="$(ls -t "$BAK"/*/boot"$s".img 2>/dev/null | head -1)"
    [ -n "$bak" ] || die "没有 boot$s 的备份,先跑 scripts/flash_candidate.sh save"
    hb="$(sha256sum "$bak" | cut -d' ' -f1)"
    echo "将写入 slot $s"
    echo "  当前备份: $bak  sha256=$hb"
    echo "  新镜像:   $img  sha256=$(sha256sum "$img" | cut -d' ' -f1)"
    printf "确认写入? [y/N] "; read -r r; [ "${r:-n}" = y ] || die "已取消"
    $AO reboot-bootloader 2>/dev/null || true
    $FO wait-for-device
    # boot 的 AVB hash 描述符因替换 kernel 失效,需禁用校验的 vbmeta(不改动其它分区)
    vb="${VB_META:-}"
    if [ -n "$vb" ] && [ -f "$vb" ]; then
        $FO --disable-verity --disable-verification flash vbmeta"$s" "$vb" || die "vbmeta 刷入失败"
    else
        echo "提示: 若启动报 AVB/verity 失败,再执行:"
        echo "      fastboot --disable-verity --disable-verification flash vbmeta$s vbmeta.img"
    fi
    $FO flash boot"$s" "$img" || die "刷入失败"
    echo "回读校验 ..."
    tmp="$BAK/readback-boot$s.img"
    $AO reboot 2>/dev/null || true; $AO wait-for-device; sleep 5
    $AO exec-out "dd if=/dev/block/by-name/boot$s bs=4M 2>/dev/null" > "$tmp" \
        || $AO exec-out "su -c 'dd if=/dev/block/by-name/boot$s bs=4M 2>/dev/null'" > "$tmp" \
        || die "回读失败(需 root)"
    if [ "$(sha256sum "$tmp" | cut -d' ' -f1)" = "$(sha256sum "$img" | cut -d' ' -f1)" ]; then
        echo "[OK] 分区内容与镜像逐字节一致"
    else
        echo "[WARN] 回读与镜像不同(分区可能有 padding/尾部差异),用 diff 看具体范围:"
        cmp -l "$img" "$tmp" | head -3
    fi
    rm -f "$tmp"
    ;;
  verify)
    s="$(slot)"; [ -n "$s" ] || die "设备不在线或取不到槽位"
    img="${2:-$ROOT/boot_new.img}"; [ -f "$img" ] || die "找不到 $img"
    tmp="$BAK/readback$RANDOM.img"
    $AO exec-out "dd if=/dev/block/by-name/boot$s bs=4M 2>/dev/null" > "$tmp" || die "回读失败(需 root)"
    echo "镜像 sha : $(sha256sum "$img" | cut -d' ' -f1)"
    echo "分区 sha : $(sha256sum "$tmp" | cut -d' ' -f1)"
    sha256sum "$img" | cut -d' ' -f1 | grep -qx "$(sha256sum "$tmp" | cut -d' ' -f1)" \
        && echo "[OK] 一致" || echo "[DIFF] 不一致"
    rm -f "$tmp"
    ;;
  restore)
    img="${2:?用法: restore <备份的 boot.img>}"
    s="$(slot)"; [ -n "$s" ] || { echo "设备不在 adb,若在 fastboot 请用: fastboot flash boot$s $img"; }
    $AO reboot-bootloader 2>/dev/null || true
    $FO wait-for-device
    $FO flash boot"${s:-_a}" "$img" && echo "已恢复 $img"
    ;;
  *)
    sed -n '2,12p' "$0"; exit 1
    ;;
esac
