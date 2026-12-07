#!/usr/bin/env bash
# OnePlus 9 Pro (lemonadep) LineageOS 24.0 / Android 17 —— Droidspaces 内核一键构建
#
# 与 oneplus9pro-kernel(OOS14 版)的根本区别:
#   基线源码 = LineageOS/android_kernel_oneplus_sm8350 @ d045affd2075 (5.4.302-qgki)
#   基线配置 = 从 ROM 自己的 boot.img 里解出的 IKCONFIG
#   => uname 与 vendor 模块 vermagic 逐字相同,CRC 才有资格谈兼容
#
# 用法: ./build.sh [--help|clean|--quiet|config|image|pack]
set -uo pipefail
unset -f rm cp mv ln mkdir 2>/dev/null || true

ROOT="$(cd "$(dirname "$0")" && pwd)"
SRC="$ROOT/src/kernel_src"
OUT="${OUT_DIR:-$ROOT/out}"
STOCK="$ROOT/config/los_stock_ikconfig"
BUILD_CFG="${CONF:-$ROOT/config/build.config}"
LOG="${LOG_FILE:-$ROOT/$(basename "${OUT_DIR:-out}").log}"
ROM_BOOT="${ROM_BOOT:-}"
IMAGE="$OUT/arch/arm64/boot/Image"

usage() {
    cat <<'EOF'
用法: ./build.sh [命令]

命令:
  (无参数)     生成 config -> 打 kABI 补丁 -> 编译 Image -> kABI 校验 -> 打包 boot_new.img
  config       只从 ROM IKCONFIG 生成 config/build.config 并做改动清单
  patch        只应用上游 GKI kABI 预留槽补丁
  image        只编译内核(不打包)
  kabi         只跑 kABI/KMI 校验
  pack         只打包(需 out/arch/arm64/boot/Image 与 boot/boot.img)
  clean        删除 out/、build.log、boot_new.img
  --quiet|-q   不实时跟随 build.log

环境变量:
  ROM_BOOT       模板 boot 镜像(默认自动找 boot/boot.img, 其次 boot_a/b.img)
  LOS_CLANG      指定 clang 可执行文件(默认按候选顺序探测)
  PATCH_VARIANT  kABI 预留槽变体 1_2_3 | 3_4_5 | 6_7_8 (默认 6_7_8)
  REF_SYMVERS    纯 stock 构建的 Module.symvers,用于漂移比对
EOF
}

# ---------- 工具链探测 ----------
pick_clang() {
    local c
    for c in "${LOS_CLANG:-}" \
             "$ROOT/toolchain/clang/bin/clang" \
             /home/yiqiu/oneplus9pro-kernel/toolchain/clang/bin/clang; do
        [ -n "$c" ] && [ -x "$c" ] && { echo "$c"; return 0; }
    done
    c="$(command -v clang || true)"
    [ -n "$c" ] && { echo "$c"; return 0; }
    return 1
}

CLANG="$(pick_clang || true)"
[ -n "$CLANG" ] || { echo "错误: 找不到 clang, 用 LOS_CLANG=/path/to/clang ./build.sh" >&2; exit 1; }
CLANG_BIN="$(cd "$(dirname "$CLANG")" && pwd)"
# 同名 llvm 工具(ld.lld/llvm-ar/...);优先用 clang 自带目录,回落到系统
tfind() {
    local t="$1"
    if [ -x "$CLANG_BIN/$t" ]; then echo "$CLANG_BIN/$t"; return; fi
    local s
    s="$(command -v "$t" || true)"
    [ -n "$s" ] && { echo "$s"; return; }
    echo ""
}

# ---------- 步骤 1: 生成 config ----------
do_config() {
    [ -f "$STOCK" ] || { echo "错误: 缺少 $STOCK (先跑 scripts/extract_boot_config.py <ROM boot.img>)" >&2; return 1; }
    mkdir -p "$ROOT/config"
    python3 "$ROOT/scripts/apply_droidspaces_config.py" "$STOCK" "$BUILD_CFG" "$ROOT/config/droidspaces_changes.tsv"
}

# ---------- 步骤 1b: kABI 补丁 ----------
# 上游 GKI 补丁有三种预留槽变体(1_2_3 / 3_4_5 / 6_7_8),用 PATCH_VARIANT 选。
# sched.h 用上游思路,user.h 因本树 user_struct 无 ANDROID_OEM_DATA_ARRAY 而走
# scripts/apply_kabi_patches.py 的等价改写(见 patches/los-5.4.302/)。
PATCH_VARIANT="${PATCH_VARIANT:-6_7_8}"
do_patches() {
    [ -d "$SRC" ] || { echo "错误: 缺少源码 $SRC" >&2; return 1; }
    python3 "$ROOT/scripts/apply_kabi_patches.py" "$SRC" --variant "$PATCH_VARIANT" || return 1
    # 主机工具补丁(与内核 ABI 无关,只是让本机能把 scripts/ 连起来)
    local hp
    for hp in "$ROOT"/patches/host/*.patch; do
        [ -f "$hp" ] || continue
        if patch -p1 -d "$SRC" --dry-run -R -s < "$hp" >/dev/null 2>&1; then
            echo "host: $(basename "$hp") 已在"
        else
            patch -p1 -d "$SRC" -s < "$hp" \
                && echo "host: 已应用 $(basename "$hp")" \
                || { echo "错误: host 补丁套不上 $hp" >&2; return 1; }
        fi
    done
}

# ---------- 步骤 2: 编译 ----------
do_image() {
    [ -d "$SRC" ] || { echo "错误: 缺少内核源码 $SRC (跑 src/fetch_los.sh)" >&2; return 1; }
    [ -f "$BUILD_CFG" ] || do_config || return 1
    do_patches || return 1
    mkdir -p "$OUT"
    cp "$BUILD_CFG" "$OUT/.config"
    echo "=== 构建开始 $(date) ==="
    echo "仓库:   $ROOT"
    echo "源码:   $SRC  (LOS commit $(cat "$SRC/.los_commit" 2>/dev/null || echo 未知))"
    echo "clang:  $("$CLANG" --version | head -1)"
    echo "config: $BUILD_CFG"

    local lld ar nm oc od re st
    # tarball 没有 .git, LOCALVERSION_AUTO 算不出 -g<hash>, 手工钉住 scm 后缀
    if [ ! -e "$SRC/.scmversion" ] && [ -f "$SRC/.los_commit" ]; then
        printf -- "-g%s\n" "$(cut -c1-12 < "$SRC/.los_commit")" > "$SRC/.scmversion"
        echo "已钉住 scm 后缀: $(tr -d '\n' < "$SRC/.scmversion")"
    fi
    lld="$(tfind ld.lld)"; ar="$(tfind llvm-ar)"; nm="$(tfind llvm-nm)"
    oc="$(tfind llvm-objcopy)"; od="$(tfind llvm-objdump)"; re="$(tfind llvm-readelf)"; st="$(tfind llvm-strip)"
    [ -n "$lld" ] || { echo "错误: 缺 ld.lld" >&2; return 1; }

    env -u BASH_ENV -u 'BASH_FUNC_rm%%' -u 'BASH_FUNC_cp%%' -u 'BASH_FUNC_mv%%' -u 'BASH_FUNC_ln%%' \
        PATH="$CLANG_BIN:/usr/bin:/bin" \
        make -C "$SRC" -j"$(nproc)" ARCH=arm64 O="$OUT" \
        CROSS_COMPILE=aarch64-linux-gnu- CLANG_TRIPLE=aarch64-linux-gnu- \
        LLVM=1 LLVM_IAS=1 CC="$CLANG" \
        LD="$lld" AS="$CLANG" AR="$ar" NM="$nm" OBJCOPY="$oc" OBJDUMP="$od" READELF="$re" STRIP="$st" \
        olddefconfig Image 2>&1 | tee "$LOG"
    return "${PIPESTATUS[0]}"
}

# ---------- 步骤 3: 校验 ----------
do_kabi() {
    local ref=""
    [ -n "${REF_SYMVERS:-}" ] && ref="$REF_SYMVERS"
    [ -z "$ref" ] && [ -f "$ROOT/config/los_stock_Module.symvers" ] && ref="$ROOT/config/los_stock_Module.symvers"
    python3 "$ROOT/scripts/check_kabi.py" "$OUT/Module.symvers" "$OUT/include/config/kernel.release" \
        --crcs "$ROOT/config/los_crcs.tsv" --modules "$ROOT/config/los_modules.tsv" \
        ${ref:+--ref "$ref"}
}

# ---------- 步骤 4: 打包 ----------
# 模板优先级: ROM_BOOT > boot/boot.img > boot/boot_a.img > boot/boot_b.img > boot/los_boot.img
pick_boot_template() {
    local c
    for c in "$ROM_BOOT" "$ROOT/boot/boot.img" "$ROOT/boot/boot_a.img" \
             "$ROOT/boot/boot_b.img" "$ROOT/boot/los_boot.img"; do
        [ -n "$c" ] && [ -f "$c" ] && { echo "$c"; return 0; }
    done
    return 1
}

do_pack() {
    [ -f "$IMAGE" ] || { echo "错误: 还没有 $IMAGE (先 ./build.sh image)" >&2; return 1; }
    local tpl
    tpl="$(pick_boot_template || true)"
    if [ -z "$tpl" ]; then
        echo "错误: 找不到模板 boot 镜像。把原始 boot.img 放到: $ROOT/boot/boot.img" >&2
        echo "      从设备取(需 root): adb shell su -c 'dd if=/dev/block/by-name/boot_$(adb -s d69e724e shell getprop ro.boot.slot_suffix 2>/dev/null | tr -d "\r\n" || echo _a) of=/sdcard/boot.img'" >&2
        echo "      或从 ROM 解出 payload-dumper 得到的 boot.img。也可 ROM_BOOT=/path ./build.sh pack" >&2
        return 1
    fi
    echo "模板: $tpl ($(stat -Lc %s "$tpl") bytes)"
    python3 "$ROOT/scripts/repack_boot.py" "$tpl" "$IMAGE" "$ROOT/boot_new.img" \
        --expect-release "$(cat "$OUT/include/config/kernel.release" 2>/dev/null || echo "")" || return 1
    echo
    echo "=== 打包差异复核 ==="
    python3 "$ROOT/scripts/diff_boot_images.py" "$tpl" "$ROOT/boot_new.img" || return 1
    ls -lh "$ROOT/boot_new.img"
    sha256sum "$ROOT/boot_new.img"
}

case "${1:-}" in
    --help|-h|help) usage; exit 0 ;;
    clean) rm -rf "$OUT" "$ROOT/boot_new.img" "$LOG"; echo "已清理 out/ boot_new.img build.log"; exit 0 ;;
    --quiet|-q) shift ;;
esac

LIVE=1
[ "${1:-}" = "--quiet" ] && { LIVE=0; shift; }

rc=0
case "${1:-all}" in
    all)
        do_config && do_image && do_kabi && do_pack; rc=$?
        ;;
    config) do_config; rc=$? ;;
    patch)  do_patches; rc=$? ;;
    image)  do_image; rc=$? ;;
    kabi)   do_kabi; rc=$? ;;
    pack)   do_pack; rc=$? ;;
    *) echo "未知命令: $1" >&2; usage >&2; rc=1 ;;
esac
exit "$rc"
