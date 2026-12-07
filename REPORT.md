# 验证记录（2026-12-07）

## 目标设备（实测，非推断）

| 项 | 值 | 来源 |
|---|---|---|
| 型号 | OnePlus 9 Pro，LE2120，LineageOS 机型名 `lemonadep` | `adb shell getprop` |
| 系统 | LineageOS 24.0-20261130-NIGHTLY-lemonadep，Android 17 / SDK 37 / CP2A.260605.016，userdebug | 同上 |
| 运行内核 | `5.4.302-qgki-gd045affd2075` SMP PREEMPT aarch64 | `uname -r` |
| 页大小 | 4096 | `getconf PAGE_SIZE` |
| 槽位/分区 | slot `_a`；boot_a=/dev/block/sde16，vendor_boot_a=sde28，dtbo_a=sde20，vbmeta_a=sde19 | `/dev/block/by-name` |
| BL 状态 | 解锁（`ro.boot.verifiedbootstate=orange`） | getprop |
| SELinux | Enforcing | getenforce |
| Root | Magisk App 已装，boot 内无 su/magisk 二进制 → 当前无 root | 路径探测 |
| 厂商模块 | 91 个 .ko（`/vendor_dlkm/lib/modules`），已加载 85 | `/proc/modules` |

## 失败原因（上一轮卡首屏）

不是签名也不是 ramdisk，是 KMI 不匹配，实测数据：

- ROM 的 vendor 模块 vermagic：`5.4.302-qgki-gd045affd2075 SMP preempt mod_unload modversions aarch64`
- 之前塞进去的 OOS14 内核 uname：`5.4.254-qgki-gd2a1055adeb0`
- `module_layout` CRC：LOS `a0ec35a1` vs OOS `dc7fd1bf`；两套内核 92 个公共符号中 **61 个 CRC 不同**
- 5.4 的 `same_magic()` 是字符串全等比较且 `CONFIG_MODULE_FORCE_LOAD` 未开
  → 模块全部 `-ENOEXEC`，含首屏必需的 `msm_drm.ko` → 卡第一屏反复重启

## 构建参数

| 项 | 值 |
|---|---|
| 源码 | `LineageOS/android_kernel_oneplus_sm8350`，分支 `lineage-24.0`，commit `d045affd20750881b9bd5321e2fa61e66bfeb50b`（= ROM 的 `-gd045affd2075`），tar sha256 `aec5fad7…1e1df9a0` |
| 配置基线 | ROM boot.img 内置 IKCONFIG（`config/los_stock_ikconfig`，5529 项） |
| uname 钉法 | `src/kernel_src/.scmversion = -gd045affd2075` + `CONFIG_LOCALVERSION="-qgki"` → `make kernelrelease` = `5.4.302-qgki-gd045affd2075` |
| 编译器 | Android clang 11.0.2（r383902b1，build 6877366）；ROM 原生用 r596125/clang 22.0.2 |
| kABI 补丁 | 上游 001（task_struct 预留槽 6/7/8）+ 本树改写的 002（user_struct RESERVE(1)） |
| host 补丁 | `patches/host/0001-extract-cert-openssl3-no-engine.patch`（Arch OpenSSL 4.1 删 ENGINE，仅影响主机工具） |
| 打包模板 | 设备当前 boot 分区 dump（header v3、page 4096），只替换 kernel |

## 校验结果（全部离线、可复现）

| # | 检查 | 命令 | 结果 |
|---|---|---|---|
| 1 | uname 与 ROM vermagic 一致 | `check_kabi.py` [1] | **一致** `5.4.302-qgki-gd045affd2075` |
| 2 | stock 重建的 ABI 与 ROM 相同 | `check_kabi.py`（stock 构建） | **0 CRC 漂移** / `module_layout=a0ec35a1` 相同 / 769 基准符号中 13 个缺失均为模块间自导出 |
| 3 | 加 Droidspaces 配置后全表面 ABI | `check_kabi.py --ref config/los_stock_Module.symvers` | **13649 个导出符号：CRC 漂移 0，导出消失 0** |
| 4 | 结构体布局未变 | `pahole -C …` 两版 vmlinux 对比 | task_struct 4032B（185 个共同成员偏移全同，sysvsem/sysvshm 落在预留槽 2944/2952）；user_struct 136B；struct net 4288B；sk_buff 240B；nsproxy 56B |
| 5 | 功能真的编进内核 | `ls out/ipc`、`nm --defined-only`、产物 IKCONFIG 回读 | `out/ipc/{shm,sem,msg,mqueue,namespace,compat}.o` 仅 delta 有；`devtmpfs_mount/create_user_ns/macvlan_common_newlink/ip_set_test` 仅 delta 有；boot_new.img 内嵌 config：MUST 18/18、RECOMMENDED 18/18、禁项 0 |
| 6 | 镜像只改了 kernel | `diff_boot_images.py` | header 页仅 2 字节变（kernel_size）、ramdisk 之后 1,835,008 字节逐字节一致、AVB0 块一致、footer 偏移已改写指向 |

## 交付物

| 文件 | 大小 | SHA-256 |
|---|---|---|
| `boot_new.img`（候选：Droidspaces 内核，模板 `boot/boot.img`） | 201,326,592 | `d27a60fd085be947acf42896acb9d4c48a13ce26cb3c86cce9178f3bf8f1ad04` |
| `out/arch/arm64/boot/Image` | 41,830,912 | `17a389935cbff36196f468cb730a881a374e24693759ba28f5aa5f9c37c2d609` |
| `boot_baseline.img`（纯 stock 重建，隔离变量/回滚参考） | 201,326,592 | `1c3d446729d26d54653bab687db99a9802fe366adc5ca401f8d4ef66cab50925` |
| `out-stock/arch/arm64/boot/Image` | 41,556,480 | `dd650af0983581246ab71cab8baa49f687273f1d6759bac9a00c1f6d3a8aa40a` |

> 重新编译会改变 `UTS_VERSION` 里的构建时间戳，因此 SHA 会变；`uname -r` 与 vermagic 不变，
> 兼容性判断不受影响。上面这组是最后一次通过全部校验的产物。
> 打包链路本身也做了防呆：`repack_boot.py --expect-release` 会核对模板里的内核版本串，
> 用错机型/错 ROM 的 boot 当模板会直接拒绝（就是上一轮卡首屏的那个坑）。
>
> **2026-12-07 清理**：`out/`、`out-stock/`、`boot_new.img`、`boot_baseline.img`、源码 tar、
> 日志与中间文件已删除，仓库只保留「适配后的 LOS 内核源码 + 基线数据 + 脚本 + 文档」。
> 上表 SHA 是删除前那一版的指纹；要再拿到镜像，把原始 boot.img 放进 `boot/` 跑 `./build.sh` 即可
> （SHA 会因时间戳不同，但 uname 与 CRC 校验结果不变）。

刷写与恢复脚本：`scripts/backup_boot.sh`、`scripts/flash_candidate.sh`、`scripts/verify_device.sh`。

## 已验证 / 未验证

**已验证（离线、可复现）**
- 源码与 ROM 同源；uname 与 vermagic 逐字相同；导出符号 ABI（CRC 与结构体偏移）与 ROM 一致
- Droidspaces 官方 MUST/RECOMMENDED 全部编进镜像，禁项保持关闭
- 打包只替换 kernel，其余字节未动

**未验证**
- 该镜像在真机上能否开机（本次约定不碰分区，未做任何刷写或临时启动）
- 厂商模块在真机上是否全部加载成功（离线只能证明 CRC/vermagic/偏移层面允许）
- Root 是否保留：`boot_new.img` **未打 Magisk**；要在保留 root 的前提下使用，需用 Magisk App 对本镜像做 patch
- Droidspaces 容器实跑：Linux init/systemd、网络（NAT/macvlan）、容器停止后重启
- SELinux 策略对新配置（USER_NS 等）是否有 denial —— 需开机后 `dmesg | grep avc`
- 完整 91 个模块的 CRC 基线（当前基准来自 vendor_boot 的 6 个 first-stage 模块 + 全表面 stock 比对）
- 设备 boot_a 的原始备份 —— 需 root（开发者选项开 ADB root）后由 `scripts/backup_boot.sh` 生成

## 建议的下一步（由你执行）

1. `scripts/backup_boot.sh` 先备份两个槽的 boot 并校验；
2. `fastboot boot boot_new.img` 临时启动（不写分区）看能否进系统；
   进去后跑 `scripts/verify_device.sh`，再看 Droidspaces 的 设置→要求→Check Requirements；
3. 通过后再用 Magisk patch `boot_new.img` 并 `fastboot flash boot_a`，必要时
   `fastboot --disable-verity --disable-verification flash vbmeta_a vbmeta.img`；
4. 任一环节卡住：`fastboot flash boot_a backup/<时间戳>/boot_a.img` 回滚。
