# OnePlus 9 Pro（LineageOS 24.0 / Android 17）Droidspaces 内核

自包含仓库：内核源码本身就入库（`src/kernel_src/`，77k 个文件），clone 后**离线**即可编译。
基于 **LineageOS 自己的内核源码与配置** 重做 Droidspaces 能力内核，
使 `uname -r` 与 ROM 的 vendor 模块 vermagic 逐字一致，从而能正常加载
`msm_drm.ko` 等厂商模块，同时具备 Droidspaces 需要的容器/命名空间/netfilter 能力。

- 目标设备：OnePlus 9 Pro（LineageOS 机型名 `lemonadep`，骁龙 888 / sm8350 / lahaina）
- 目标系统：LineageOS 24.0 nightly（Android 17）
- ROM 内核：`5.4.302-qgki-gd045affd2075`（GKI KMI `android12-5.4`）
- 基线源码：`LineageOS/android_kernel_oneplus_sm8350` 分支 `lineage-24.0`，
  commit `d045affd20750881b9bd5321e2fa61e66bfeb50b`（即 ROM 里那个 `-gd045affd2075`）
- 基线配置：从 ROM `boot.img` 内置 IKCONFIG 解出的真实 `.config`
  （`config/los_stock_ikconfig`，187KB）
- 产物：`out/arch/arm64/boot/Image` + `boot_new.img`（只替换 kernel 的 LOS boot）

## 为什么不能在 OOS14 内核上直接跑 LOS 24

`../oneplus9pro-kernel`（OOS14 版）的内核是 `5.4.254-qgki-gd2a1055adeb0`。实测数据：

| 项 | LOS 24.0 | OOS 14 |
|---|---|---|
| vendor 模块 vermagic | `5.4.302-qgki-gd045affd2075 SMP preempt mod_unload modversions aarch64` | `5.4.254-qgki-gd2a1055adeb0 ...` |
| `module_layout` CRC | `a0ec35a1` | `dc7fd1bf` |
| 92 个公共符号里 CRC 漂移 | — | **61 个不同** |

5.4 的模块加载器把 vermagic 当字符串全等比较（`kernel/module.c` 的 `same_magic()`，
不匹配直接 `-ENOEXEC`，且 `CONFIG_MODULE_FORCE_LOAD` 未开），
CRC 不一致还会报 `disagrees about version of symbol`。
两者叠加 => LOS 的 vendor 模块**一个都加载不进来**，显示（`msm_drm.ko`）、触控、
Wi-Fi 全缺 => 卡首屏反复重启。这与 Droidspaces 能力无关，属于「能否开机」的门槛。

结论：跨 ROM 复用的前提不是「同大版本 5.4」，而是**同 KMI 基线（源码 commit + config）**，
所以这里改成直接从 LOS 源码编。

## 快速开始

```bash
# 1) 源码已在仓库里(含 kABI 补丁与 .scmversion 版本钉),clone 即用
#    需要重新取原始 tar 校验源码时才用: make fetch (~210MB tar, 解压 ~1.4G)

# 2) 放一份原始 boot 镜像作打包模板(默认路径 boot/boot.img)
#    a) 从设备 dump(需 root, 注意槽位):
#       adb shell su -c 'dd if=/dev/block/by-name/boot_a of=/sdcard/boot.img'   # 当前在 slot a
#       adb pull /sdcard/boot.img boot/boot.img
#    b) 或直接用 ROM 里的 boot.img: cp <ROM>/boot.img boot/boot.img
#    也接受 boot/boot_a.img、boot/boot_b.img、boot/los_boot.img, 或 ROM_BOOT=/path

# 3) 一键: config -> kABI 补丁 -> 编译 -> 校验 -> 打包出 boot_new.img
./build.sh
```

`./build.sh --help` 看全部命令；也可分步 `make config` / `make image` / `make kabi` / `make pack`。

## 目录结构

```
├── build.sh / Makefile          构建入口(config / patch / image / kabi / pack / clean)
├── REPORT.md                    验证记录:设备实测、校验结果、产物 SHA-256、已验证与未验证
├── LOG.md                       过程与决策记录
├── docs/upstream-kernel-configuration.md   Droidspaces 官方内核要求原文(2026-12 取)
├── src/kernel_src/              LOS 内核源码树 (入库; 已打 kABI/host 补丁, .scmversion 钉住 uname)
├── config/
│   ├── los_stock_ikconfig       ROM 真实 config (由 scripts/extract_boot_config.py 生成)
│   ├── build.config             stock + Droidspaces 白名单改动 (实际编译用)
│   ├── droidspaces_changes.tsv  改了哪些开关的清单
│   ├── los_crcs.tsv             ROM vendor 模块引用的 769 个符号 CRC 基准
│   ├── los_exports.tsv          模块之间自导出的符号(不算内核缺失)
│   ├── los_modules.tsv          ROM vendor 模块清单 + vermagic
│   └── los_stock_Module.symvers 纯 stock 构建的导出符号基线(make refsymvers 复现)
├── patches/
│   ├── upstream-gki/            上游 GKI kABI 预留槽补丁(6_7_8 / 3_4_5 / 1_2_3 + 002)
│   ├── los-5.4.302/             本树适配版 002(user_struct 无 ANDROID_OEM_DATA_ARRAY)
│   └── host/                    只影响编译主机的小补丁
├── scripts/
│   ├── extract_boot_config.py   boot.img -> IKCONFIG
│   ├── extract_module_crcs.py   vendor_boot.img -> 模块 CRC / vermagic / 自导出符号
│   ├── apply_droidspaces_config.py / apply_kabi_patches.py
│   ├── check_kabi.py            uname + CRC + 全表面漂移校验(刷入前必跑)
│   ├── check_running_config.py  按官方清单核对某个 config(设备或本仓库)
│   ├── repack_boot.py / diff_boot_images.py
│   ├── backup_boot.sh           只读备份启动分区 + SHA-256 + 回读校验(需 root)
│   ├── flash_candidate.sh       save / temp / flash / verify / restore
│   └── verify_device.sh         开机后的实机验证(只读)
└── boot/                        放原始 boot.img 作打包模板(默认 boot/boot.img, 不入库)
```

## Droidspaces 在 LOS 基线上要补的开关

从 `config/los_stock_ikconfig` 实测,LOS 24 关闭了这些容器相关项,需打开：

- must-have：`SYSVIPC` `POSIX_MQUEUE` `PID_NS` `DEVTMPFS` `NETFILTER_XT_MATCH_ADDRTYPE`
  （`IPC_NS` 由 SYSVIPC/POSIX_MQUEUE + NAMESPACES 自动选中）
- 推荐：`USER_NS` `MACVLAN` `IP_SET(+HASH_IP/HASH_NET)` `NETFILTER_XT_SET`
  `NETLINK_DIAG` `NETFILTER_XT_TARGET_LOG` `NETFILTER_XT_MATCH_RECENT`
  `IP{,6}_NF_TARGET_REJECT` `IP6_NF_NAT` `TMPFS_POSIX_ACL` `TMPFS_XATTR`
- 保持关闭：`CFS_BANDWIDTH` `CGROUP_PIDS`（无可用 KABI 补丁）
- 已经开着，无需动：`OVERLAY_FS` `MEMCG` `CGROUP_BPF` `NAMESPACES` `NET_NS` `UTS_NS`
  `VETH` `BRIDGE` `DUMMY` `TUN` `NF_NAT` `NF_CONNTRACK`

`SYSVIPC`/`POSIX_MQUEUE` 会把字段加进 `task_struct` / `user_struct`，直接改会漂 CRC，
所以要用 `ANDROID_KABI_RESERVE` 预留槽回填（`patches/`），改完必须 `make kabi` 复验。

## 刷写与验证

`./build.sh pack` 会做两件事：用 `repack_boot.py --expect-release` 核对模板里的内核
确实就是本仓库要复现的 `uname -r`（对不上直接拒绝，避免又刷出一个 vermagic 不符的卡首屏
镜像），再用 `diff_boot_images.py` 确认「只有 kernel 变了」。

```bash
# 1) 校验(FAIL 就别刷)
./build.sh kabi

# 2) 临时启动验证(不写分区,重启即失效)
fastboot boot boot_new.img

# 3) 确认没问题后,禁用 AVB 校验再刷(无 OEM 私钥无法重签 boot 的 hash descriptor)
fastboot --disable-verity --disable-verification flash vbmeta vbmeta.img
fastboot flash boot_a boot_new.img     # 当前在 slot a 时

# 4) Root 用 Magisk 对 boot_new.img 做 patch 后再刷(config 与 Root 方案无关)
```

开机后确认：

```bash
adb shell uname -r            # 必须是 5.4.302-qgki-gd045affd2075
adb shell getenforce          # Enforcing
adb shell dmesg | grep -iE "version magic|disagrees about version"   # 应为空
```

## 与 OOS14 仓库的关系

| | oneplus9pro-kernel | 本仓库 |
|---|---|---|
| 源码 | OnePlusOSS OOS14 + vendor 补全 | LineageOS lineage-24.0 |
| config 基线 | 设备 `/proc/config.gz` | ROM boot.img 的 IKCONFIG |
| uname | 5.4.254-qgki-gd2a1055adeb0 | 5.4.302-qgki-gd045affd2075 |
| CRC 基准 | 2098 符号(设备 __versions) | 769 符号(vendor_boot .ko) + 纯 stock 构建参照 |
| 适用 | OOS/ColorOS 14 | LineageOS 24.0（Android 17） |

> 换 ROM 版本（例如 LOS 25 或 LOS 24 的其它 nightly）时，vermagic 里的 commit 会变，
> 必须重新按 `uname -r` 对齐基线：先 `extract_boot_config.py` 取新 config，
> 再确认新 ROM 的 `5.4.xxx-qgki-g<hash>` 与源码 commit 一致。

## 完整复现（本仓库已按此跑通）

```bash
# 0) 取 ROM 的真实配置与模块基准(有 boot.img / vendor_boot.img 即可)
python3 scripts/extract_boot_config.py <ROM>/boot.img -o config/los_stock_ikconfig
python3 scripts/extract_module_crcs.py <ROM>/vendor_boot.img -o config/los

# 1) 源码已在库中(clone 即用)。如需从零重取原始 tar:
#    FORCE=1 src/fetch_los.sh && ./build.sh patch   (会抹掉补丁, 必须重新 apply)

# 2) 基线: 用 ROM 原版 config 编一遍, 证明源码+工具链能复现 ROM 的 ABI
CONF=$PWD/config/los_stock_ikconfig OUT_DIR=$PWD/out-stock ./build.sh image
cp out-stock/Module.symvers config/los_stock_Module.symvers
python3 scripts/check_kabi.py out-stock/Module.symvers out-stock/include/config/kernel.release
#   -> [PASS] uname 一致, 769 个基准符号 0 CRC 漂移, module_layout=a0ec35a1

# 3) 候选: 打上 kABI 补丁 + Droidspaces 白名单再编一遍
./build.sh image
python3 scripts/check_kabi.py out/Module.symvers out/include/config/kernel.release \
    --ref config/los_stock_Module.symvers
#   -> [PASS] 13649 个导出符号 CRC 漂移 0、导出消失 0

# 4) 布局复核(CRC 不等于偏移, 这一层要单独看)
pahole -C task_struct out/vmlinux; pahole -C task_struct out-stock/vmlinux

# 5) 打包并交叉核对差异(模板默认取 boot/boot.img)
cp <ROM>/boot.img boot/boot.img && ./build.sh pack
python3 scripts/diff_boot_images.py boot/boot.img boot_new.img
```

实测细节与结论见 `REPORT.md`；过程与决策记录见 `LOG.md`。

## 状态

- 离线校验全部通过：uname 逐字一致、导出符号 0 漂移、结构体偏移不变、功能确实编进镜像
- **未做真机验证**（本轮约定不碰分区）：能否开机、模块是否全部加载、容器实跑、
  Magisk root 保留 —— 见 `REPORT.md` 的「已验证 / 未验证」
