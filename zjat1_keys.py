#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import serial
import struct
import threading
import queue
import time
import numpy as np
import cv2
import subprocess as sp
import math
import os
import datetime

# ------------------- 雷达配置命令 -------------------
def send_command(ser, cmd_bytes, expect_ack=True):
    """发送命令并等待ACK，返回True/False"""
    ser.write(cmd_bytes)
    if not expect_ack:
        return True
    time.sleep(0.1)
    ack = ser.read(20)
    if ack and ack[0:4] == b'\xFD\xFC\xFB\xFA':
        return True
    return False

def configure_radar(ser):
    """配置雷达参数：使能配置、设置参数、结束配置"""
    enable_cmd = bytes.fromhex('FD FC FB FA 04 00 FF 00 01 00 04 03 02 01')
    if not send_command(ser, enable_cmd):
        print("[Radar] 使能配置失败")
        return False
    time.sleep(0.1)

    set_params_cmd = bytes.fromhex('FD FC FB FA 06 00 02 00 64 02 00 00 04 03 02 01')
    if not send_command(ser, set_params_cmd):
        print("[Radar] 设置参数失败")
        return False
    time.sleep(0.1)

    end_cmd = bytes.fromhex('FD FC FB FA 02 00 FE 00 04 03 02 01')
    if not send_command(ser, end_cmd):
        print("[Radar] 结束配置失败")
        return False
    print("[Radar] 配置完成：最小速度=0 km/h，双向检测")
    return True

# ------------------- 雷达数据解析 -------------------
def parse_radar_frame(data):
    if len(data) < 10:
        return None
    if data[0:4] != b'\xF4\xF3\xF2\xF1' or data[-4:] != b'\xF8\xF7\xF6\xF5':
        return None
    data_len = struct.unpack('<H', data[4:6])[0]
    expected_len = 6 + data_len + 4
    if len(data) != expected_len:
        return None
    payload = data[6:6+data_len]
    if len(payload) < 2:
        return None
    target_count = payload[0]
    # alarm = payload[1]
    targets = []
    offset = 2
    for i in range(target_count):
        if offset + 5 > len(payload):
            break
        angle_raw = payload[offset]
        distance = payload[offset+1]
        dir_byte = payload[offset+2]
        speed_val = payload[offset+3]
        snr = payload[offset+4]
        speed = speed_val
        direction = 'Approaching' if (dir_byte & 0x01) == 0 else 'Receding'
        angle = angle_raw - 0x80
        targets.append({
            'angle': angle,
            'distance': distance,
            'speed': speed,
            'direction': direction,
            'snr': snr,
        })
        offset += 5
    return targets

def radar_reader(port, baud, target_queue):
    """雷达读取线程，自动重连并配置"""
    while True:
        try:
            ser = serial.Serial(port, baud, timeout=1)
            print(f"[Radar] 串口 {port} 已打开")
            configure_radar(ser)
            break
        except Exception as e:
            print(f"[Radar] 打开串口失败: {e}, 5秒后重试...")
            time.sleep(5)

    buffer = bytearray()
    while True:
        try:
            if ser.in_waiting:
                buffer.extend(ser.read(ser.in_waiting))
                while True:
                    start = buffer.find(b'\xF4\xF3\xF2\xF1')
                    if start == -1:
                        if len(buffer) > 4:
                            buffer = buffer[-4:]
                        break
                    if len(buffer) - start < 10:
                        break
                    data_len = struct.unpack('<H', buffer[start+4:start+6])[0]
                    frame_len = 6 + data_len + 4
                    if len(buffer) - start >= frame_len:
                        frame = buffer[start:start+frame_len]
                        targets = parse_radar_frame(frame)
                        if targets is not None:
                            print(f"[Radar] 收到 {len(targets)} 个目标")
                            if target_queue.full():
                                try:
                                    target_queue.get_nowait()
                                except queue.Empty:
                                    pass
                            target_queue.put(targets)
                        buffer = buffer[start+frame_len:]
                    else:
                        break
        except serial.SerialException as e:
            print(f"[Radar] 串口错误: {e}, 重新连接中...")
            ser.close()
            time.sleep(2)
            try:
                ser = serial.Serial(port, baud, timeout=1)
                print("[Radar] 重新连接成功")
                buffer.clear()
            except Exception as e2:
                print(f"[Radar] 重新连接失败: {e2}")
                time.sleep(3)
        except Exception as e:
            print(f"[Radar] 线程异常: {e}")
            buffer.clear()
        time.sleep(0.01)

# ------------------- 目标管理类 -------------------
class TargetManager:
    def __init__(self, snr_threshold=0):
        self.targets = []
        self.locked_index = 0
        self.last_update = time.time()
        self.snr_threshold = snr_threshold

    def update(self, new_targets):
        if not new_targets:
            return
        filtered = [t for t in new_targets if t['snr'] > self.snr_threshold]
        filtered.sort(key=lambda x: x['distance'])
        self.targets = filtered
        self.last_update = time.time()
        if self.locked_index >= len(self.targets):
            self.locked_index = 0 if self.targets else -1

    def get_locked_target(self):
        if self.targets and 0 <= self.locked_index < len(self.targets):
            return self.targets[self.locked_index]
        return None

    def select(self, index):
        if 0 <= index < len(self.targets):
            self.locked_index = index

    def switch_next(self):
        if len(self.targets) > 1:
            self.locked_index = (self.locked_index + 1) % len(self.targets)
        elif self.targets:
            self.locked_index = 0

# ------------------- 摄像头标定 -------------------
CAM_FOV = 60          # 摄像头水平视场角（度），根据实际调整
CAM_WIDTH = 640
CAM_HEIGHT = 480
PIXEL_PER_DEG = (CAM_WIDTH/2) / (CAM_FOV/2)

def angle_to_pixel_x(angle):
    return int(CAM_WIDTH/2 + angle * PIXEL_PER_DEG)

# ------------------- 主窗口按钮 -------------------
BTN_SWITCH = (10, CAM_HEIGHT-60, 150, CAM_HEIGHT-10)
BTN_QUIT   = (CAM_WIDTH-150, CAM_HEIGHT-60, CAM_WIDTH-10, CAM_HEIGHT-10)

def draw_buttons(frame):
    cv2.rectangle(frame, (BTN_SWITCH[0], BTN_SWITCH[1]), (BTN_SWITCH[2], BTN_SWITCH[3]), (200,200,200), -1)
    cv2.putText(frame, "Switch", (BTN_SWITCH[0]+20, BTN_SWITCH[1]+30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0,0,0), 2)
    cv2.rectangle(frame, (BTN_QUIT[0], BTN_QUIT[1]), (BTN_QUIT[2], BTN_QUIT[3]), (0,0,200), -1)
    cv2.putText(frame, "Quit", (BTN_QUIT[0]+40, BTN_QUIT[1]+30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255,255,255), 2)

def mouse_callback(event, x, y, flags, param):
    mgr, running_flag = param
    if event == cv2.EVENT_LBUTTONDOWN:
        if (BTN_SWITCH[0] <= x <= BTN_SWITCH[2] and BTN_SWITCH[1] <= y <= BTN_SWITCH[3]):
            mgr.switch_next()
            print("[UI] Switch target")
        elif (BTN_QUIT[0] <= x <= BTN_QUIT[2] and BTN_QUIT[1] <= y <= BTN_QUIT[3]):
            print("[UI] Quit")
            running_flag[0] = False

# ------------------- 雷达小地图绘制 -------------------
RADAR_MAP_SIZE = 200
RADAR_CENTER = (100, 100)
RADAR_MAX_DIST = 50

def draw_radar_mini(frame, mgr):
    overlay = frame.copy()
    x0, y0 = 10, 10
    cv2.rectangle(overlay, (x0, y0), (x0+RADAR_MAP_SIZE, y0+RADAR_MAP_SIZE), (0,0,0), -1)
    cv2.addWeighted(overlay, 0.6, frame, 0.4, 0, frame)

    center_x = x0 + RADAR_CENTER[0]
    center_y = y0 + RADAR_CENTER[1]
    for angle_deg in range(0, 181, 30):
        rad = math.radians(angle_deg)
        x = center_x + RADAR_CENTER[0] * math.sin(rad)
        y = center_y - RADAR_CENTER[1] * math.cos(rad)
        cv2.line(frame, (center_x, center_y), (int(x), int(y)), (0,255,0), 1)

    for dist in range(10, RADAR_MAX_DIST+1, 10):
        radius = int((dist / RADAR_MAX_DIST) * RADAR_CENTER[0])
        cv2.circle(frame, (center_x, center_y), radius, (0,255,0), 1)
        cv2.putText(frame, f"{dist}m", (center_x+5, center_y-radius-5),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.3, (0,255,0), 1)

    locked = mgr.get_locked_target()
    for t in mgr.targets:
        angle = t['angle']
        dist = t['distance']
        if dist > RADAR_MAX_DIST:
            continue
        rad = math.radians(angle + 90)
        r = (dist / RADAR_MAX_DIST) * RADAR_CENTER[0]
        x = center_x + r * math.cos(rad)
        y = center_y - r * math.sin(rad)
        if locked and t is locked:
            cv2.circle(frame, (int(x), int(y)), 7, (0,255,0), -1)
            cv2.circle(frame, (int(x), int(y)), 7, (255,255,255), 1)
        else:
            cv2.circle(frame, (int(x), int(y)), 5, (0,255,255), -1)
            cv2.circle(frame, (int(x), int(y)), 5, (255,255,255), 1)

    cv2.rectangle(frame, (x0, y0), (x0+RADAR_MAP_SIZE, y0+RADAR_MAP_SIZE), (0,255,0), 1)

# ------------------- 信息窗口绘制 -------------------
INFO_WIDTH = 400
INFO_HEIGHT = 300

def draw_info_panel(mgr):
    info_img = np.zeros((INFO_HEIGHT, INFO_WIDTH, 3), dtype=np.uint8)
    y = 20
    cv2.putText(info_img, "=== Target Info ===", (20, y),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0,255,255), 2)
    y += 30

    total = len(mgr.targets)
    cv2.putText(info_img, f"Total targets: {total}", (20, y),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255,255,255), 1)
    y += 25

    locked = mgr.get_locked_target()
    if locked:
        cv2.putText(info_img, "Lock status: LOCKED", (20, y),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0,255,0), 1)
    else:
        cv2.putText(info_img, "Lock status: UNLOCKED", (20, y),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0,0,255), 1)
    y += 30

    if locked:
        cv2.putText(info_img, "--- Current Locked Target ---", (20, y),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0,255,255), 1)
        y += 25
        cv2.putText(info_img, f"Distance: {locked['distance']} m", (20, y),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 1)
        y += 20
        cv2.putText(info_img, f"Speed: {locked['speed']} km/h", (20, y),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 1)
        y += 20
        cv2.putText(info_img, f"Direction: {locked['direction']}", (20, y),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 1)
        y += 20
        cv2.putText(info_img, f"Angle: {locked['angle']} deg", (20, y),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 1)
        y += 20
        cv2.putText(info_img, f"SNR: {locked['snr']}", (20, y),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 1)
    else:
        cv2.putText(info_img, "No target locked", (20, y),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (100,100,100), 2)

    y = INFO_HEIGHT - 80
    cv2.putText(info_img, "--- Target List ---", (20, y),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0,255,255), 1)
    y += 20
    for i, t in enumerate(mgr.targets):
        if i >= 5:
            cv2.putText(info_img, "...", (20, y), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255,255,255), 1)
            break
        mark = ">" if i == mgr.locked_index else " "
        dir_abbr = "A" if t['direction'] == "Approaching" else "R"
        line = f"{mark} #{i+1}: {t['distance']}m {t['speed']}km/h {dir_abbr}"
        cv2.putText(info_img, line, (20, y), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255,255,255), 1)
        y += 15

    return info_img

# ------------------- 主程序 -------------------
def main():
    def pick_radar_port():
        import glob
        for pat in ("/dev/serial/by-id/*", "/dev/ttyUSB*", "/dev/ttyACM*"):
            hits = sorted(glob.glob(pat))
            if hits:
                return hits[0]
        return "/dev/ttyUSB0"

    RADAR_PORT = pick_radar_port()
    print("[Main] Radar port: %s" % RADAR_PORT, flush=True)
    RADAR_BAUD = 115200
    target_queue = queue.Queue(maxsize=5)

    # 启动雷达线程
    t_radar = threading.Thread(target=radar_reader,
                                args=(RADAR_PORT, RADAR_BAUD, target_queue),
                                daemon=True)
    t_radar.start()
    print("[Main] Radar thread started")

    mgr = TargetManager(snr_threshold=0)

    # ---------- CSI 摄像头管道 ----------
    command = [
        'rpicam-vid', '-t', '0',
        '--width', str(CAM_WIDTH),
        '--height', str(CAM_HEIGHT),
        '--framerate', '30',
        '--codec', 'yuv420',
        '-o', '-'
    ]
    try:
        pipe = sp.Popen(command, stdout=sp.PIPE, stderr=sp.DEVNULL, bufsize=10**8)
    except Exception as e:
        print(f"[Camera] 无法启动摄像头管道: {e}")
        return
    print("[Camera] CSI 摄像头管道已启动")

    frame_bytes = CAM_WIDTH * CAM_HEIGHT * 3 // 2

    # 创建窗口
    cv2.namedWindow("Radar Fusion - Main", cv2.WINDOW_NORMAL)
    cv2.resizeWindow("Radar Fusion - Main", CAM_WIDTH, CAM_HEIGHT)
    cv2.namedWindow("Radar Fusion - Info", cv2.WINDOW_NORMAL)
    cv2.resizeWindow("Radar Fusion - Info", INFO_WIDTH, INFO_HEIGHT)

    running = [True]
    fullscreen = False
    want_shot = False
    print('[Keys] Space/J=next  K=prev  1-9=direct  F=fullscreen  S=shot  Q/Esc=quit')
    cv2.setMouseCallback("Radar Fusion - Main", mouse_callback, (mgr, running))

    try:
        while running[0]:
            # 读取摄像头帧
            raw_data = pipe.stdout.read(frame_bytes)
            if not raw_data:
                print("[Camera] 管道读取为空")
                break
            if len(raw_data) < frame_bytes:
                continue

            yuv_data = np.frombuffer(raw_data, dtype=np.uint8).reshape((CAM_HEIGHT * 3 // 2, CAM_WIDTH))
            frame = cv2.cvtColor(yuv_data, cv2.COLOR_YUV2BGR_I420)

            # 获取最新雷达数据
            while not target_queue.empty():
                new_targets = target_queue.get_nowait()
                mgr.update(new_targets)

            # 键盘处理
            key = cv2.waitKey(1) & 0xFF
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
                print("[Keys] Space/J=next  K=prev  1-9=直选  F=全屏  S=截图  Q/Esc=退出")

            # 在主窗口绘制目标框
            locked_target = mgr.get_locked_target()
            for t in mgr.targets:
                angle = t['angle']
                dist = t['distance']
                speed = t['speed']
                direction = t['direction']
                x = angle_to_pixel_x(angle)
                if 0 <= x < CAM_WIDTH:
                    if locked_target and t is locked_target:
                        cv2.rectangle(frame, (x-40, CAM_HEIGHT//2-40),
                                      (x+40, CAM_HEIGHT//2+40), (0,255,0), 2)
                        dir_arrow = "->" if direction == "Approaching" else "<-"
                        info = f"Ang:{angle} Vel:{speed}km/h {dir_arrow}"
                        cv2.putText(frame, info, (x-40, CAM_HEIGHT//2-50),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0,255,0), 1)
                    else:
                        cv2.circle(frame, (x, CAM_HEIGHT//2), 6, (0,255,255), -1)
                        cv2.putText(frame, f"{dist}m", (x+10, CAM_HEIGHT//2-10),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255,255,255), 1)

            # 绘制小地图和按钮
            draw_radar_mini(frame, mgr)
            draw_buttons(frame)

            # 显示主窗口
            cv2.imshow("Radar Fusion - Main", frame)

            # 显示信息窗口
            info_img = draw_info_panel(mgr)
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
                want_shot = False

    except KeyboardInterrupt:
        print("\n[Main] 用户中断")
    except Exception as e:
        print(f"[Main] 异常: {e}")
    finally:
        pipe.terminate()
        cv2.destroyAllWindows()
        print("[Main] 退出")

if __name__ == "__main__":
    main()
