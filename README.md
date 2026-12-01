# 雷达锁定演示系统 · Radar Lock Demo

树莓派 + HLK-LD2451 24GHz 毫米波雷达 + CSI 摄像头，做成《战争雷霆》风格的雷达锁定界面：
左侧 PPI 小地图（方位线、距离环、目标点），主画面用绿色锁定框套住目标并显示相对角度 / 速度 / 接近方向，
底部两个虚拟按钮切换目标和退出，另一个独立窗口输出目标总数、锁定状态和目标列表。触摸屏手持运行，开机自启。

- **技术栈**：Python 3 · OpenCV · pyserial · 多线程 · Raspbian 13 (aarch64) · HLK-LD2451 24GHz 毫米波 · systemd
- **协议**：GNU GPL-3.0（见 [LICENSE](LICENSE)）
- **预览**：`screenshots/main.png`、`screenshots/info.png`（待补，拍法见 [screenshots/README.txt](screenshots/README.txt)）

> 校园科技节作品，**不是武器，也不是火控系统**：只有一个被动接收的毫米波雷达模块和一台摄像头，
> 输出的是"目标在哪个方位、多远、多快"，没有任何发射、瞄准或控制外部装置的能力。

## 功能

- **PPI 小地图**：方位刻度线、10/20/30/40/50 m 距离环，锁定目标画大绿点，其余目标黄点
- **视觉锁定框**：按摄像头水平 FOV 把雷达角度换算成像素横坐标，绿色方框套住锁定目标，框下显示 `Ang / Vel / 接近方向`
- **虚拟按钮 + 键盘双控**：屏幕底部 `Switch` 切目标、`Quit` 退出；没有触摸时用键盘，键位见「键盘操作」一节
- **信息窗口**：目标总数、锁定状态、当前目标的距离/速度/方向/角度/SNR、前 5 个目标列表
- **串口自恢复**：断线自动重连，重连后自动重发配置命令
- **开机自启**：systemd 服务 + 启动脚本，插电即用

## 硬件

| 部件 | 型号 / 规格 | 说明 |
| --- | --- | --- |
| 主控 | Raspberry Pi（本机为 aarch64，内核 6.12.47+rpt-rpi-v8） | 需要桌面环境，界面用 OpenCV 窗口显示 |
| 雷达 | HLK-LD2451（海凌科 24GHz 毫米波，UART TTL 3.3V） | 输出角度、距离、方向、速度、SNR |
| 摄像头 | CSI 摄像头（libcamera / `rpicam-vid`） | 取 640×480@30 的 YUV420 管道帧 |
| 显示 | HDMI / DSI 触摸屏 | 主窗口 + 信息窗口 |
| 供电 | 锂电池 + 5V/3A 升压 | 供电不足会反复重启甚至写坏 SD 卡 |
| 结构 | 屏幕下方支架 + 纸箱/3D 打印外壳 | 雷达与摄像头固定在屏幕背面 |

## 接线

LD2451 → 树莓派（UART TTL，3.3V 电平）：

| LD2451 | 树莓派 | 备注 |
| --- | --- | --- |
| VIN | 5V（引脚 2 / 4） | 模块丝印是 `VIN`，不是 `VCC` |
| GND | GND（引脚 6） | 必须共地 |
| TX | RXD / GPIO15（引脚 10） | 交叉接 |
| RX | TXD / GPIO14（引脚 8） | 交叉接 |

用 USB-TTL 调试时同样 **TX↔RX 交叉**，波特率 **115200 8N1**，设备名一般是 `/dev/ttyUSB0`。
树莓派上先 `raspi-config` → Interface → Serial，关掉串口控制台、打开硬件串口。

## 通信协议

数据帧（雷达 → 上位机）：

```
F4 F3 F2 F1 | LEN(2, 小端) | PAYLOAD | F8 F7 F6 F5
```

`PAYLOAD` = `目标数(1) + 报警(1) + 目标 × N`，每个目标 5 字节：

| 字段 | 长度 | 说明 |
| --- | --- | --- |
| 角度 | 1 | 原始值减 `0x80`，单位度（有符号） |
| 距离 | 1 | 单位 m |
| 方向 | 1 | `bit0 = 0` 靠近，`= 1` 远离 |
| 速度 | 1 | 单位 km/h（**取低字节**，别把方向字节当高字节） |
| SNR | 1 | 信噪比，用来过滤杂波 |

配置命令（命令头 `FD FC FB FA`，帧尾 `04 03 02 01`）：

```
使能配置  FD FC FB FA 04 00 FF 00 01 00 04 03 02 01
设置参数  FD FC FB FA 06 00 02 00 64 02 00 00 04 03 02 01
结束配置  FD FC FB FA 02 00 FE 00 04 03 02 01
```

「设置参数」把**最小速度阈值压到 0 km/h、双向检测**——APP 里滑块最小值只有 1 km/h，
站着不动的人会漏检，必须用串口命令改，这是"能锁到静止目标"的关键。
调试记录、命令含义和现场排查顺序见 [docs/ld2451-protocol.md](docs/ld2451-protocol.md)。

## 目录结构

```
zjat1.py                 主程序（雷达解析 + 摄像头融合 + 双窗口 UI）
requirements.txt         pyserial / numpy / opencv-python
deploy/
  radar.service          systemd 单元（User=xhl，DISPLAY=:0）
  start_radar.sh         启动脚本（等 5 s 再起窗口）
docs/
  ld2451-protocol.md     帧格式、三条配置命令、踩坑记录
tools/
  pull_from_pi.py        从树莓派免密拉取源码（Windows 用 .cmd 包装）
  pull_over_ssh.py       首次用密码登录并写入公钥
  setup_key.cmd          一键配置免密登录
screenshots/             界面截图（main.png / info.png 待补）
```

## 快速开始

```bash
sudo apt install -y python3-opencv python3-numpy python3-serial
# 或者
pip install -r requirements.txt

python3 zjat1.py
```

常用参数都在文件顶部集中修改：

| 变量 | 含义 | 默认 |
| --- | --- | --- |
| `RADAR_PORT` | 雷达串口 | `/dev/ttyUSB0` |
| `RADAR_BAUD` | 波特率 | `115200` |
| `CAM_FOV` | 摄像头水平视场角 | `60`（**必须按实际镜头标定**，否则框会偏） |
| `CAM_WIDTH` / `CAM_HEIGHT` | 采集分辨率 | `640 × 480` |
| `RADAR_MAX_DIST` | 小地图量程 | `50` m |
| `snr_threshold` | 杂波过滤门限 | `0`（现场有干扰再往上抬） |

## 键盘操作（没有触摸也能跑）

触摸屏不接、或者触摸坏了，插一个 USB 键盘就能完整操作，不需要鼠标：

| 按键 | 作用 |
| --- | --- |
| `空格` / `J` / `N` | 锁定下一个目标 |
| `K` | 锁定上一个目标 |
| `1` — `9` | 直接锁定第 N 个目标（比轮流切换快） |
| `F` | 全屏 / 退出全屏（1024×600 屏上更清楚） |
| `S` | 截图，存到 `~/shots/shot_<时间>.png` 与同名前缀 `_info.png` |
| `Q` / `Esc` | 退出程序 |
| `H` | 在终端打印键位表 |

键盘能用的前提是**窗口有焦点**。既没触摸也没鼠标时，X 的焦点可能停在别处，按键会丢给根窗口。
`deploy/start_radar.sh` 里已经用 `xdotool` 在启动后自动激活主窗口；手动救场：

```bash
export DISPLAY=:0 XAUTHORITY=/home/xhl/.Xauthority
xdotool windowactivate --sync "$(xdotool search --name 'Radar Fusion - Main' | head -1)"
```

按键加强版是 `zjat1_keys.py`（由 `tools/make_keys_variant.py` 从 `zjat1.py` 生成，原文件不动），
`start_radar.sh` 优先启动它；触摸或鼠标回来以后两者都能用，屏幕上的按钮照样可以点。

## 开机自启

```bash
cp deploy/start_radar.sh /home/xhl/start_radar.sh
chmod +x /home/xhl/start_radar.sh

sudo cp deploy/radar.service /etc/systemd/system/radar.service
sudo systemctl daemon-reload
sudo systemctl enable --now radar.service
journalctl -u radar.service -n 50 -f
```

`radar.service` 里写死了 `User=xhl`、`DISPLAY=:0`、`XAUTHORITY=/home/xhl/.Xauthority`，
换用户名或换桌面会话时这三处要一起改，否则服务显示 active 但窗口起不来。

## 已知问题

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 速度显示 256 km/h | 把方向字节当成了速度高字节 | 已修正：`speed = payload[offset+3]` |
| 信息窗口乱码 | OpenCV 自带字体不支持中文 | 界面文字全部改英文；需要中文得用 PIL 贴字 |
| `[Radar] Thread exception: [Errno 5]` | 串口被占用 / 供电抖动 | 换口、加 udev 固定设备名、雷达单独供电 |
| `no cameras available` | CSI 摄像头没被 libcamera 识别 | `rpicam-hello --list`，检查排线方向 |
| 屏幕反复重启、只亮红灯 | 电池或升压模块带载不足 | 换线换升压，先量带载电压 |
| 锁不到静止的人 | 雷达最小速度阈值 | 用配置命令把阈值设为 0 |
| `RADAR_PORT` 每次不一样 | USB 枚举顺序会变 | 写 udev 规则固定成 `/dev/radar` |

## 路线图

- [ ] `CAM_FOV` 用棋盘格实地标定，把结果写进 README
- [ ] 目标航迹（多帧关联）替代"每帧重置列表"，锁定不再跳
- [ ] udev 规则固定 `/dev/radar` 与 `/dev/cam`
- [ ] PPI 扫描线做成真正的 TWS（边扫边跟）
- [ ] 界面截图与演示视频

## 实测环境

| 项 | 值 |
| --- | --- |
| 硬件 | Raspberry Pi（aarch64），内核 `6.12.47+rpt-rpi-v8` |
| 系统 | `Raspbian GNU/Linux 13 (trixie)` |
| 主机名 / 用户 | `SZSYXHL` / `xhl` |
| 服务 | `radar.service`：`enabled` + `active`，`zjat1.py` 常驻运行 |
| 备注 | 仓库里的 `zjat1.py`、`deploy/start_radar.sh` 与机上一份逐行 diff 为 0 差异 |

<!-- 拍好截图后取消下面两行注释 -->
![主界面](screenshots/main.png)
![信息窗口](screenshots/info.png)

## 协议

**GNU General Public License v3.0**，完整条款见 [LICENSE](LICENSE)。

Copyright (C) 2026 xhl（OI-SZ-Xe）

本程序是自由软件：你可以依据自由软件基金会发布的 GNU 通用公共许可证第 3 版（或你选择的任何更新版本）的条款，
再分发和/或修改它。本程序出于"有用"的目的分发，但不附带任何担保，甚至不包含适销性或特定用途适用性的默示担保。
详见 GNU 通用公共许可证；如果没有收到副本，见 <https://www.gnu.org/licenses/>。
