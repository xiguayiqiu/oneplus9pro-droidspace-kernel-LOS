#!/usr/bin/env bash
# 只读备份当前设备的启动相关分区,记录槽位/大小/SHA-256,并二次回读校验。
# 用法: scripts/backup_boot.sh [adb序列号]      (默认取唯一连接的设备)
# 需要 root: adb root(userdebug) 或设备上可用的 su。
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ADB="${ADB:-adb}"
SER="${1:-}"
[ -n "$SER" ] && A="$ADB -s $SER" || A="$ADB"

command -v "$ADB" >/dev/null || { echo "找不到 adb(用 ADB=/path/adb 指定)" >&2; exit 1; }
$A get-state >/dev/null 2>&1 || { echo "设备不在线" >&2; exit 1; }

run_root() {  # 以 root 执行命令
    if [ "$HAD_ROOT" = adb ]; then $A shell "$@"; else $A shell "su -c '$*'" 2>/dev/null || $A shell "su 0 $*"; fi
}
if [ "$($A shell id -u 2>/dev/null | tr -d '\r')" = "0" ]; then HAD_ROOT=adb
elif $A shell "su -c id" 2>/dev/null | grep -q "uid=0"; then HAD_ROOT=su
else echo "需要 root: 先 adb root(开发者选项打开 ADB root)或确保设备上有 su" >&2; exit 1; fi
echo "root 通道: $HAD_ROOT"

TS="$(date +%Y%m%d-%H%M%S)"
OUT="$ROOT/backup/$TS"
mkdir -p "$OUT"
slot="$($A shell getprop ro.boot.slot_suffix | tr -d '\r\n ')"
uname_r="$($A shell uname -r | tr -d '\r\n')"
{
    date -Is
    $A shell getprop ro.product.model
    $A shell getprop ro.build.fingerprint
    $A shell getprop ro.lineage.version
    $A shell getprop ro.build.version.release
    echo "slot=$slot  kernel=$uname_r"
    $A shell getenforce
    $A shell cat /proc/cmdline
} > "$OUT/device.txt" 2>&1
cp "$OUT/device.txt" "$OUT/README.txt"
echo "当前槽位: $slot   内核: $uname_r"

: > "$OUT/sha256sums.txt"
for base in boot vendor_boot dtbo init_boot vbmeta vbmeta_system vbmeta_vendor; do
    for suf in _a _b; do
        p="/dev/block/by-name/${base}${suf}"
        sz="$(run_root "blockdev --getsize64 $p" | tr -dc '0-9')"
        [[ "$sz" =~ ^[0-9]+$ ]] && [ "$sz" -gt 1048576 ] || continue
        f="$OUT/${base}${suf}.img"
        printf "读取 %s (%s bytes) ... " "$p" "$sz"
        if [ "$HAD_ROOT" = adb ]; then
            $A exec-out "dd if=$p bs=4M 2>/dev/null" > "$f"
        else
            $A exec-out "su -c 'dd if=$p bs=4M 2>/dev/null'" > "$f"
        fi
        h1="$(sha256sum "$f" | cut -d' ' -f1)"
        h2="$(run_root "sha256sum $p" | tr -d '\r\n' | cut -d' ' -f1)"
        if [ -n "$h2" ] && [ "$h1" != "$h2" ]; then
            echo "回读校验不一致! $h1 vs $h2" >&2; exit 1
        fi
        echo "OK  $h1  (设备侧 $(stat -c %s "$f") bytes)"
        printf "%s  %s\tsize=%s\tdevice=%s\tverify=%s\n" "$h1" "$(basename "$f")" "$sz" "$p" \
            "${h2:-same-device-absent}" >> "$OUT/sha256sums.txt"
    done
done
echo
echo "备份完成: $OUT"
echo "恢复单个分区示例: adb reboot bootloader && fastboot flash ${slot:+boot$slot} $OUT/boot${slot}.img"
