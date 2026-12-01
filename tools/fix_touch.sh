#!/usr/bin/env bash
# 触摸屏回来了以后，把它认出来、启用、并且把坐标映射到指定的显示器。
#
#   bash tools/fix_touch.sh              # 默认等 30 秒、映射到 HDMI-1
#   OUT=HDMI-1 WAIT=0 bash tools/fix_touch.sh
#
# 树莓派 4B + 1024x600 HDMI 触摸屏：触摸走 USB HID，显示走 HDMI-1。

set -u

export DISPLAY="${DISPLAY:-:0}"
export XAUTHORITY="${XAUTHORITY:-$HOME/.Xauthority}"
OUT="${OUT:-HDMI-1}"
WAIT="${WAIT:-30}"

command -v xinput >/dev/null 2>&1 || { echo "没装 xinput：sudo apt install -y xinput"; exit 1; }

# X 里除了虚拟设备就是触摸候选；vc4-hdmi-* 是 HDMI 音频的假指针，要排除
find_touch() {
    xinput list --name-only 2>/dev/null \
        | grep -viE 'virtual core|xtest|vc4-hdmi|^$' \
        | head -n 3
}

echo "== USB 上现在有哪些设备 =="
lsusb | grep -viE 'root hub|Hub$' || true
echo

i=0
until [ "$i" -ge "$WAIT" ]; do
    CAND="$(find_touch)"
    if [ -n "$CAND" ]; then
        break
    fi
    i=$((i + 1))
    printf '\r等待触摸设备出现… %ss' "$i"
    sleep 1
done
echo

if [ -z "${CAND:-}" ]; then
    cat <<'EOF'

没检测到触摸设备。先查这三处，按顺序：
  1. 触摸屏那根 USB（触摸/TOUCH）线插上了吗？插在树莓派本体上，别插那个 4 口 hub
  2. 供电够吗：vcgencmd get_throttled     （0x0 才正常；0x50005 = 当前欠压 + 降频）
  3. 插上后看内核认不认：dmesg | tail -20   应出现 "hid-generic ... Touch" 之类
EOF
    exit 2
fi

echo "== 找到候选设备 =="
echo "$CAND"
echo

echo "$CAND" | while IFS= read -r name; do
    [ -z "$name" ] && continue
    id="$(xinput list --id-only "$name" 2>/dev/null | head -n1)"
    [ -z "$id" ] && continue
    xinput enable "$id" 2>/dev/null
    if xinput map-to-output "$id" "$OUT" 2>/dev/null; then
        echo "[OK] $name (id=$id) 已启用并映射到 $OUT"
    else
        echo "[--] $name (id=$id) 启用完成，映射失败（可能不是指针设备，忽略）"
    fi
done

echo
echo "== 当前指针设备 =="
xinput list --short | sed -n '1,12p'

echo
echo "== 显示器 =="
xrandr --listmonitors 2>/dev/null | sed -n '1,5p'

cat <<EOF

若坐标方向不对（上下镜像/旋转 90°），把下面这行加到
/etc/X11/xorg.conf.d/40-touchscreen.conf 的 Section "InputClass" 里：

    Option "TransformationMatrix" "1 0 0 0 1 0 0 0 1"     # 正常
    # 旋转 180° 用 "-1 0 1 0 -1 1 0 0 1"，旋转 90° 用 "0 1 0 -1 0 1 0 0 1"
EOF
