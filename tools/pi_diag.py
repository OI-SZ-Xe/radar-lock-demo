#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""树莓派触摸失灵远程诊断：一次连上去把输入相关状态全 dump 出来。"""
import sys
import paramiko

HOST, USER = "192.168.10.13", "xhl"

CMDS = [
    ("lsusb", "lsusb"),
    ("lsusb -t", "lsusb -t 2>/dev/null"),
    ("/dev/input/by-path", "ls -l /dev/input/ 2>/dev/null; echo; ls -l /dev/input/by-path/ 2>/dev/null"),
    ("input devices 摘要", "grep -E 'Name=|Handlers=' /proc/bus/input/devices"),
    ("usb/hid 内核日志", "(journalctl -k -n 400 --no-pager 2>/dev/null || dmesg 2>/dev/null) | grep -iE 'usb|hid|input:|over-current|touch|goodix|ilitek' | tail -25"),
    ("Xorg 输入设备", "grep -iE 'input device|touch|libinput|Using input' /var/log/Xorg.0.log 2>/dev/null | tail -25"),
    ("进程环境", "ps -eo pid,user,args | grep -E '[z]jat1|[X]org|[w]ayfire|[l]abwc' "),
    ("xinput --list", "export DISPLAY=:0 XAUTHORITY=/home/xhl/.Xauthority; which xinput >/dev/null 2>&1 && xinput --list || echo 'xinput 未安装'"),
    ("xinput 设备属性(触控)", "export DISPLAY=:0 XAUTHORITY=/home/xhl/.Xauthority; for id in $(xinput list --id-only 2>/dev/null); do n=$(xinput list --name-only $id 2>/dev/null); case \"$n\" in *[Tt]ouch*|*[Gg]oodix*|*ILITEK*|*Wave*) echo \"--- id=$id  $n\"; xinput list-props $id 2>/dev/null | grep -iE 'Enabled|Matrix|Coordinate|Mapping'; esac; done"),
    ("显示器与输出", "export DISPLAY=:0 XAUTHORITY=/home/xhl/.Xauthority; which xrandr >/dev/null 2>&1 && xrandr --listmonitors && xrandr | head -8 || echo 'xrandr 未安装'"),
]


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    cli = paramiko.SSHClient()
    cli.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    cli.connect(HOST, 22, USER, key_filename=r"C:\Users\Admin\.ssh\id_ed25519",
                look_for_keys=True, timeout=12, banner_timeout=20)

    for title, cmd in CMDS:
        print("\n" + "=" * 70)
        print("### " + title)
        print("=" * 70)
        _in, out, err = cli.exec_command("bash -lc %s" % repr(cmd), timeout=40)
        text = out.read().decode("utf-8", "replace").rstrip()
        rc = out.channel.recv_exit_status()
        print(text if text else "(空)")
        if rc != 0:
            e = err.read().decode("utf-8", "replace").strip()
            if e:
                print("[stderr] " + e[:400])
    cli.close()


if __name__ == "__main__":
    main()
