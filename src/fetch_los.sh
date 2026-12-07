#!/usr/bin/env bash
# 断点续传下载 LOS 24.0 sm8350 内核源码 tar, 多镜像轮换 (单实例 flock)
set -u
exec 9>/tmp/los-fetch.lock; flock -n 9 || { echo "已有实例在跑"; exit 0; }
SRC=/home/yiqiu/oneplus9pro-kernel-LOS/src
SHA=d045affd20750881b9bd5321e2fa61e66bfeb50b
URLS=(
 "https://ghfast.top/https://github.com/LineageOS/android_kernel_oneplus_sm8350/archive/$SHA.tar.gz"
 "https://gh-proxy.com/https://github.com/LineageOS/android_kernel_oneplus_sm8350/archive/$SHA.tar.gz"
 "https://gh-proxy.org/https://github.com/LineageOS/android_kernel_oneplus_sm8350/archive/$SHA.tar.gz"
 "https://codeload.github.com/LineageOS/android_kernel_oneplus_sm8350/tar.gz/$SHA"
)
TAR="$SRC/los-24.0.tar.gz"
for i in $(seq 1 900); do
  gzip -t "$TAR" 2>/dev/null && { echo "DOWNLOAD_OK $(stat -c %s "$TAR")"; break; }
  u="${URLS[$((i % ${#URLS[@]}))]}"
  timeout 180 curl -sL -C - --connect-timeout 15 --speed-limit 3000 --speed-time 30 -o "$TAR" "$u" 2>/dev/null
  sleep 2
done
gzip -t "$TAR" 2>/dev/null || { echo "DOWNLOAD_FAIL $(stat -c %s "$TAR" 2>/dev/null)"; exit 1; }
# 源码已入库:默认不覆盖已有工作树(会抹掉 kABI 补丁与 .scmversion)
if [ -d "$SRC/kernel_src" ] && [ "${FORCE:-}" != 1 ]; then
    echo "已存在 $SRC/kernel_src (含已应用的 kABI/host 补丁), 未覆盖。"
    echo "确实要用原始 tar 重新解压: FORCE=1 $0"
    echo "重新解压后必须再跑一次: ../build.sh patch"
    exit 0
fi
rm -rf "$SRC/kernel_src.tmp" "$SRC/kernel_src"; mkdir -p "$SRC/kernel_src.tmp"
tar xzf "$TAR" -C "$SRC/kernel_src.tmp" || { echo "EXTRACT_FAIL"; exit 1; }
mv "$SRC/kernel_src.tmp/$(ls "$SRC/kernel_src.tmp")" "$SRC/kernel_src" && rmdir "$SRC/kernel_src.tmp"
printf '%s\n' "$SHA" > "$SRC/kernel_src/.los_commit"
sha256sum "$TAR" | awk '{print $1}' > "$SRC/los-24.0.tar.gz.sha256"
echo "EXTRACTED $(du -sh "$SRC/kernel_src" | cut -f1)"
