#!/bin/bash
sleep 5
export DISPLAY=:0
export XAUTHORITY=/home/xhl/.Xauthority
cd /home/xhl

APP=/home/xhl/zjat1_keys.py
[ -f "$APP" ] || APP=/home/xhl/zjat1.py

# 没有触摸/鼠标时，把输入焦点硬塞给主窗口，否则 waitKey 收不到按键
(
  for i in $(seq 1 20); do
    sleep 1
    if command -v xdotool >/dev/null 2>&1; then
      id=$(xdotool search --name "Radar Fusion - Main" 2>/dev/null | head -n1)
      if [ -n "$id" ]; then
        xdotool windowactivate --sync "$id" 2>/dev/null && break
      fi
    fi
  done
) &

exec /usr/bin/python3 -u "$APP"