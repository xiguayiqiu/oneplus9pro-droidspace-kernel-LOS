# OnePlus 9 Pro (lemonadep) LineageOS 24.0 / Android 17 Droidspaces 内核
# 基线: LineageOS/android_kernel_oneplus_sm8350 @ d045affd2075 (5.4.302-qgki)

.PHONY: all help config image kabi pack stock refsymvers fetch clean

help:
	@echo "可用目标:"
	@echo "  make fetch     重取 LOS 内核源码 tar (源码已入库, 一般不需要; FORCE=1 才覆盖)"
	@echo "  make config    从 ROM IKCONFIG 生成 Droidspaces 用 config"
	@echo "  make image     编译内核 Image(模块仍由 ROM 提供)"
	@echo "  make kabi      校验 uname / vendor 模块 CRC / 全表面漂移"
	@echo "  make pack      只替换 kernel 打包 boot_new.img"
	@echo "  make all       fetch 之后的完整流程 (config->image->kabi->pack)"
	@echo "  make refsymvers 用纯 LOS 原版 config 编一遍,产出 CRC 参照基线"
	@echo "  make clean     清理编译产物"
	@echo ""
	@echo "环境变量: ROM_BOOT=<boot.img> LOS_CLANG=<clang> REF_SYMVERS=<Module.symvers>"

all:
	./build.sh

config:
	./build.sh config

image:
	./build.sh image

kabi:
	./build.sh kabi

pack:
	./build.sh pack

fetch:
	./src/fetch_los.sh

# 纯原版 config 构建一次,得到与 ROM 同源的 Module.symvers 作为漂移参照
refsymvers:
	cp config/los_stock_ikconfig out/.config
	./build.sh image
	cp out/Module.symvers config/los_stock_Module.symvers
	@echo "参照基线已存 config/los_stock_Module.symvers,重跑 make kabi 会带上 --ref"

clean:
	rm -rf out boot_new.img build.log
	@echo "已清理 out/ boot_new.img build.log"
