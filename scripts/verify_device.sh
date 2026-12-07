#!/usr/bin/env bash
# 刷入候选内核后的实机验证(只读)。用法: scripts/verify_device.sh [adb序列号]
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ADB="${ADB:-adb}"
SER="${1:-}"
[ -n "$SER" ] && A="$ADB -s $SER" || A="$ADB"
EXPECT_KERNEL="${EXPECT_KERNEL:-5.4.302-qgki-gd045affd2075}"
sh_() { $A shell "$@" 2>&1 | tr -d '\r'; }
root_() { if [ "$HAD_ROOT" = adb ]; then $A shell "$@"; else $A shell "su -c '$*'"; fi; }
fail=0

if [ "$(sh_ 'id -u' | tr -dc 0-9)" = "0" ]; then HAD_ROOT=adb
elif sh_ "su -c id" | grep -q "uid=0"; then HAD_ROOT=su
else HAD_ROOT=none; echo "提示: 无 root,以下带 [root] 的项会跳过"; fi
echo "root 通道: $HAD_ROOT"

echo
echo "== 启动与内核 =="
u="$(sh_ 'uname -r')"
echo "  uname -r = $u"
[ "$u" = "$EXPECT_KERNEL" ] || { echo "  FAIL: 与 ROM 模块 vermagic 不一致"; fail=1; }
echo "  page size = $(sh_ 'getconf PAGE_SIZE')"
echo "  SELinux   = $(sh_ getenforce)"
echo "  slot      = $(sh_ 'getprop ro.boot.slot_suffix')"

if [ "$HAD_ROOT" != none ]; then
    echo
    echo "== 模块加载 [root] =="
    tot="$(root_ 'ls /vendor_dlkm/lib/modules/*.ko 2>/dev/null | wc -l' | tr -dc 0-9)"
    ld="$(root_ 'wc -l < /proc/modules' | tr -dc 0-9)"
    echo "  模块文件 ${tot:-?} 个, 已加载 ${ld:-?} 个"
    bad="$(root_ "dmesg | grep -icE 'version magic|disagrees about version|Unknown symbol'" | tr -dc 0-9)"
    echo "  模块拒绝加载的报错行数: ${bad:-0}"
    [ "${bad:-0}" = "0" ] || { root_ "dmesg | grep -iE 'version magic|disagrees about version' | head -6" | sed 's/^/    /'; fail=1; }
    warn="$(root_ "dmesg | grep -icE 'taint|firmware.*failed'" | tr -dc 0-9)"
    echo "  taint/firmware 相关行: ${warn:-0}"
    echo
    echo "== 运行中的内核配置 [root] =="
    root_ 'cat /proc/config.gz' > "$ROOT/cache/device_config.gz" 2>/dev/null
    if [ -s "$ROOT/cache/device_config.gz" ]; then
        python3 "$ROOT/scripts/check_running_config.py" "$ROOT/cache/device_config.gz" | sed 's/^/  /'
    else
        echo "  取不到 /proc/config.gz(内核可能未开 IKCONFIG)"
    fi
fi

echo
echo "== 基本功能 =="
echo "  显示: $(sh_ 'dumpsys SurfaceFlinger --display-id' | head -1)"
echo "  触控: $(sh_ 'getevent -pl' | grep -c 'add device') 个输入设备"
echo "  网络: $(sh_ 'dumpsys connectivity | grep -m1 "NetworkAgentInfo"') "
echo "  Wi-Fi: $(sh_ 'dumpsys wifi | grep -m1 "Wi-Fi is"')"
echo "  USB : $(sh_ 'getprop sys.usb.state') / adb=$(sh_ 'getprop service.adb.tcp.port' | head -c 8)"

echo
echo "== Droidspaces =="
if [ "$HAD_ROOT" != none ]; then
    ds="$(root_ 'ls /data/local/Droidspaces 2>/dev/null | head -3' )"
    echo "  数据目录: ${ds:-未初始化}"
    bin="$(root_ 'ls /data/adb/droidspaces/droidspaces /data/local/tmp/droidspaces 2>/dev/null | head -1' | tr -d '\n')"
    if [ -n "$bin" ]; then echo "  droidspaces check:"; root_ "$bin check" 2>&1 | head -30 | sed 's/^/    /'; else echo "  未找到 droidspaces 二进制,请在 App 内跑 设置->要求->Check Requirements"; fi
else
    echo "  请在 App 内: 设置 -> 要求 -> Check Requirements"
fi

echo
[ "$fail" = 0 ] && echo "[OK] 内核与模块层面无失败项" || echo "[FAIL] 存在失败项,见上"
exit "$fail"
