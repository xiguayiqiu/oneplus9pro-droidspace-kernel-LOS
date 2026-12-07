# LOG

## 2026-12-07

### 起因：Android 17（LineageOS 24.0）卡首屏反复重启

设备已刷 LOS 24.0 nightly（`lineage-24.0-20261130-nightly-lemonadep`），刷入
`oneplus9pro-kernel`（OOS14 基线）产出的 boot 后卡第一屏并反复重启。

定位证据（全部离线取自 `~/下载/lin/` 的 ROM 镜像）：

- LOS boot.img 内置内核：`Linux version 5.4.302-qgki-gd045affd2075`，
  clang `Android (15071444) 22.0.2 / r596125`，`CONFIG_LOCALVERSION="-qgki"` + `LOCALVERSION_AUTO=y`
- LOS vendor_boot.img 里 first-stage 模块 6 个（含 `msm_drm.ko`），
  vermagic 全部是 `5.4.302-qgki-gd045affd2075 SMP preempt mod_unload modversions aarch64`
- LOS 与 OOS14 两套内核的公共符号 92 个里 **61 个 CRC 不同**，
  `module_layout` 分别 `a0ec35a1` / `dc7fd1bf`
- `boot/boot_b.img`（OOS 仓库里的模板）与 `~/下载/lin/boot.img` **sha256 相同**，
  即那次构建实际是拿 LOS 的分区 dump 当模板、把 kernel 换成 OOS 的 5.4.254
  => 版本与 CRC 双重不匹配，vendor 模块全拒 => 显示驱动缺失 => 卡首屏

与 `oneplus9pro-kernel/README.md` 「三道门槛」中的第 2、3 条一致；
这次属于第 2 条（vendor 模块 CRC/vermagic）在第 1 条之外的另一种失败：跨 ROM 后基线整体不同。

### 处理：另起 LOS 基线仓库（本目录）

- 基线源码：`LineageOS/android_kernel_oneplus_sm8350` `lineage-24.0` @ `d045affd2075`
  （分支 HEAD 与 ROM 的 `-gd045affd2075` 正好一致），经 gh-proxy 取 tar，解压 1.6G
- 基线配置：`scripts/extract_boot_config.py` 从 ROM boot.img 解出 IKCONFIG
  → `config/los_stock_ikconfig`
- CRC 基准：`scripts/extract_module_crcs.py` 从 vendor_boot.img 解出
  `config/los_crcs.tsv`（337 符号）与 `config/los_modules.tsv`（vermagic）
- boot 重打包：`scripts/repack_boot.py` 已用 LOS 自己的 kernel 做原样往返测试，
  输出与原分区 dump 逐字节一致（含 AVB0 块与 footer）
- 工具链：ROM 用 clang r596125；本机候选为 OOS 仓库自带的 clang 11（r383902b1）
  与系统 clang 23。`build.sh` 按候选顺序探测，可用 `LOS_CLANG=` 覆盖

### 实机只读采集（USB，序列号 d69e724e）

| 项 | 值 |
|---|---|
| 型号 | LE2120 / OnePlus9Pro（LineageOS 机型名 `lemonadep`，即 9 Pro） |
| 系统 | LineageOS 24.0-20261130-NIGHTLY-lemonadep，Android **17**（SDK 37，CP2A.260605.016），userdebug |
| vendor 指纹 | OnePlus/OnePlus9Pro:14/UKQ1.230924.001/R.209d31b（沿用 OOS14 厂商 blob） |
| 运行内核 | `5.4.302-qgki-gd045affd2075`，aarch64，页 4096，`#1 SMP PREEMPT Nov 30 2026` |
| 槽位/分区 | `_a`；boot_a=sde16 boot_b=sde43 vendor_boot_a=sde28 dtbo_a=sde20 vbmeta_a=sde19 |
| BL / AVB | `ro.boot.verifiedbootstate=orange`（已解锁） |
| SELinux | Enforcing |
| Root | Magisk App 已装但无 su/magisk 二进制 → 当前 boot 不含 root；`adb root` 被开发者选项挡住 |
| cmdline 关键项 | `cgroup_disable=pressure log_buf_len=1M printk.disable_uart=1 swiotlb=0 cgroup.memory=nokmem,nosocket` |
| 模块 | `/vendor/lib/modules → /vendor_dlkm/lib/modules` 共 91 个 .ko，已加载 85；无 root 不可读 |

### Droidspaces 官方要求（上游文档 2026-12）

`Documentation/Kernel-Configuration.md` 的 GKI(5.4+) 一节：

- 必打 kABI 补丁：SYSVIPC 用 `below-kernel-6.12` 的 001（预留槽变体 6_7_8 / 3_4_5 / 1_2_3），
  5.10 及以下再加 002（POSIX_MQUEUE 的 mq_bytes）
- 配置白名单见 `scripts/apply_droidspaces_config.py`，与上游一致
- 明确禁止：`CFS_BANDWIDTH`、`CGROUP_PIDS`（改结构体大小，上千符号漂移）；
  也禁止用关 `MODVERSIONS` / 强制加载模块绕过
- 实测差距（`scripts/check_running_config.py` 跑 ROM IKCONFIG）：MUST 12/18、RECOMMENDED 6/18；
  缺的 must-have 正是 SYSVIPC / POSIX_MQUEUE / IPC_NS / PID_NS / DEVTMPFS /
  NETFILTER_XT_MATCH_ADDRTYPE。候选 config：MUST 18/18、RECOMMENDED 18/18、禁项 0
- ROM 的 `CONFIG_MODULE_SIG=n` → 不涉及签名信任链，不得开启

### 基线一致性核对

- 源码：`git ls-remote` 显示 `lineage-24.0` HEAD 即 `d045affd2075…`，与 ROM 的
  `-gd045affd2075` 同源；Makefile 为 5.4.302 ✓
- uname 复现：tarball 无 .git，写 `src/kernel_src/.scmversion = -gd045affd2075`，
  `make kernelrelease` → `5.4.302-qgki-gd045affd2075` ✓ 与 vermagic 逐字相同
- KABI 槽位：本树 `task_struct` 有 `ANDROID_KABI_RESERVE(1..8)`（include/linux/sched.h:1477-1484）；
  `user_struct` 只有 `RESERVE(1)(2)`，**没有** 上游 002 假设的 `ANDROID_OEM_DATA_ARRAY(1,2)`
  → 上游第二段套不上，按本树布局改写为 `patches/los-5.4.302/002_posix_mqueue_padding_this_tree.patch`，
  由 `scripts/apply_kabi_patches.py` 幂等应用
- 主机依赖：Arch 的 OpenSSL 4.1 删除 ENGINE API，`scripts/extract-cert` 链接失败
  → `patches/host/0001-extract-cert-openssl3-no-engine.patch`（只影响 host 工具）
- 打包：`repack_boot.py` 对 LOS 分区 dump 原样往返逐字节一致；
  header v3 / PAGE_SIZE=4096 与 `build.config.msm.lahaina` 相符
- 工具链：ROM 用 clang r596125；先用 clang 11（r383902b1）编，resolved config 只多出
  编译器派生项（CLANG_VERSION/AS_VERSION/CC_HAS_*），不动结构体；CRC 有异常再换

### 交付边界（本次确认）

只产出镜像与校验报告，不刷任何分区、不重启进 fastboot；备份/刷写/恢复命令由用户执行。

### 待办 / 未验证

- [x] kABI 预留槽确认与本树补丁
- [x] uname 复现
- [ ] stock 基线编译 → 与 delta 编译的 Module.symvers 比对（CRC 漂移必须为 0）
- [ ] `check_kabi.py` PASS（含 vendor_boot 的 337 符号 + module_layout）
- [ ] boot_new.img 与打包差异复核（`diff_boot_images.py`）
- [ ] 设备 root（开发者选项开 ADB root）后：备份 boot_a/boot_b 并校验、取 91 个 .ko
      做完整 CRC 基线、抓 dmesg/pstore
- [ ] 实机启动、Droidspaces Requirements 检查、容器起停 —— 均未验证

### 打包入口调整（同日，按需求）

- 模板默认路径改为 `boot/boot.img`（放进来即可 `./build.sh pack`），
  兼容次序：`ROM_BOOT` > `boot/boot.img` > `boot/boot_a.img` > `boot/boot_b.img` > `boot/los_boot.img`
- `pack` 现在自带两步核对：`repack_boot.py --expect-release`（模板 KMI 必须等于本次
  复现的 `uname -r`，负例已实测会拒绝）＋ `diff_boot_images.py`（确认只有 kernel 变化）
- 重跑结果：kabi PASS（13649 符号 0 漂移），`boot_new.img` sha256 更新见 `REPORT.md`

### 清理（同日）

按「只保留适配 Droidspaces 的内核源码状态」：
- 删除 `out/`、`out-stock/`（3.1G 构建产物）、`boot_new.img`、`boot_baseline.img`、
  `src/los-24.0.tar.gz`（210M，已解压）、`config/los_ramdisk.cpio`（51M 中间物）、`cache/` 临时件
- 保留：`src/kernel_src`（已打 kABI 补丁 + `.scmversion`/`.los_commit` 钉版本）、
  `config/` 基线数据、`patches/`、`scripts/`、`docs/`、三份 md
- `boot/`、`cache/` 改为占位 README；`.git` gc 到 236K；仓库 4.8G → 1.5G
- 复现镜像：把原始 boot.img 放进 `boot/`，`./build.sh` 走 config→patch→image→kabi→pack

### 源码入库（同日，纠正）

上一版清理时把 `src/kernel_src/` 留在版本库外（只靠 fetch 脚本），不符合本仓库
「自包含、clone 即可离线编译」的定位。已纠正：

- `.gitignore` 去掉 `/src/kernel_src/`，77,411 个源码文件全部纳入跟踪（仓库 77,522 文件，`.git` 553M）
- 树内含本次适配痕迹，属于交付物的一部分：
  `include/linux/sched.h`、`include/linux/sched/user.h` 的 KABI 预留槽改动，
  `scripts/extract-cert.c` 的 host 兼容改动，`.scmversion=-gd045affd2075`、`.los_commit`
- 最大文件 31MB（`drivers/staging/fw-api/hw/qca6750/v1/lithium_top_reg.h`），
  未触及 GitHub 100MB 限制；源码 tar（210MB）仍不入库
- `src/fetch_los.sh` 加了保护：默认不覆盖已有工作树（会抹掉补丁），
  需 `FORCE=1` 显式覆盖，且覆盖后必须再跑 `./build.sh patch`
