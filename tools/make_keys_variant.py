# -*- coding: utf-8 -*-
"""从 zjat1.py 生成键盘加强版 zjat1_keys.py（不改原文件）。"""
import re

SRC = r"C:\Users\Admin\Documents\deepseek-harness\default-workspace\radar-lock-system\zjat1.py"
DST = r"C:\Users\Admin\Documents\deepseek-harness\default-workspace\radar-lock-system\zjat1_keys.py"

code = open(SRC, encoding="utf-8").read().replace("\r\n", "\n")

# 1) 补 import
if "\nimport os\n" not in code:
    code = code.replace("import subprocess as sp\nimport math",
                        "import subprocess as sp\nimport math\nimport os\nimport datetime")

# 2) TargetManager 增加按序号直选
if "def select(self, index):" not in code:
    code = code.replace("    def switch_next(self):",
                        "    def select(self, index):\n"
                        "        if 0 <= index < len(self.targets):\n"
                        "            self.locked_index = index\n\n"
                        "    def switch_next(self):")

# 3) 键盘分支
old_key = """            key = cv2.waitKey(1) & 0xFF
            if key == ord('q'):
                break
            elif key == ord(' '):
                mgr.switch_next()
                print("[Keyboard] Space: switch target")"""

new_key = """            key = cv2.waitKey(1) & 0xFF
            if key in (ord('q'), 27):
                print("[Keyboard] Quit")
                break
            elif key in (ord(' '), ord('j'), ord('n')):
                mgr.switch_next()
                print("[Keyboard] Next target -> #%d" % (mgr.locked_index + 1))
            elif key == ord('k'):
                if mgr.targets:
                    mgr.select((mgr.locked_index - 1) % len(mgr.targets))
                print("[Keyboard] Prev target -> #%d" % (mgr.locked_index + 1))
            elif ord('1') <= key <= ord('9'):
                idx = key - ord('1')
                if idx < len(mgr.targets):
                    mgr.select(idx)
                    print("[Keyboard] Direct lock -> #%d" % (idx + 1))
                else:
                    print("[Keyboard] No target #%d (only %d)" % (idx + 1, len(mgr.targets)))
            elif key == ord('f'):
                fullscreen = not fullscreen
                prop = cv2.WINDOW_FULLSCREEN if fullscreen else cv2.WINDOW_NORMAL
                cv2.setWindowProperty("Radar Fusion - Main", cv2.WND_PROP_FULLSCREEN, prop)
                print("[Keyboard] Fullscreen: %s" % fullscreen)
            elif key in (ord('s'), ord('p')):
                want_shot = True
            elif key == ord('h'):
                print("[Keys] Space/J=next  K=prev  1-9=直选  F=全屏  S=截图  Q/Esc=退出")"""

if old_key not in code:
    raise SystemExit("找不到键盘处理块，先看看 zjat1.py 是否被改过")
code = code.replace(old_key, new_key)

# 4) 初始化变量 + 启动打印键位
if "fullscreen = False" not in code:
    code = code.replace(
        "    running = [True]\n    cv2.setMouseCallback",
        "    running = [True]\n    fullscreen = False\n    want_shot = False\n"
        "    print('[Keys] Space/J=next  K=prev  1-9=direct  F=fullscreen  S=shot  Q/Esc=quit')\n"
        "    cv2.setMouseCallback")

# 5) 截图放在 info_img 画完之后（避免引用未定义变量）
old_tail = """            info_img = draw_info_panel(mgr)
            cv2.imshow("Radar Fusion - Info", info_img)"""
new_tail = """            info_img = draw_info_panel(mgr)
            cv2.imshow("Radar Fusion - Info", info_img)

            if want_shot:
                shot_dir = os.path.join(os.path.expanduser("~"), "shots")
                os.makedirs(shot_dir, exist_ok=True)
                stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                main_path = os.path.join(shot_dir, "shot_%s.png" % stamp)
                info_path = os.path.join(shot_dir, "shot_%s_info.png" % stamp)
                cv2.imwrite(main_path, frame)
                cv2.imwrite(info_path, info_img)
                print("[Keyboard] Saved: %s" % main_path)
                want_shot = False"""
if old_tail not in code:
    raise SystemExit("找不到 info_img 绘制块")
code = code.replace(old_tail, new_tail)


# 6) 串口自动识别：CH340 重新枚举后 ttyUSB0 会变成 ttyUSB1，写死就会 Errno 5
old_port = "    RADAR_PORT = '/dev/ttyUSB0'   # 根据实际情况修改"
new_port = """    def pick_radar_port():
        import glob
        for pat in ("/dev/serial/by-id/*", "/dev/ttyUSB*", "/dev/ttyACM*"):
            hits = sorted(glob.glob(pat))
            if hits:
                return hits[0]
        return "/dev/ttyUSB0"

    RADAR_PORT = pick_radar_port()
    print("[Main] Radar port: %s" % RADAR_PORT, flush=True)"""
if old_port in code:
    code = code.replace(old_port, new_port)
else:
    print("WARN: 没找到 RADAR_PORT 行，跳过串口自动识别")
open(DST, "w", encoding="utf-8", newline="\n").write(code)
print("written:", DST)
print("lines:", code.count("\n") + 1)
