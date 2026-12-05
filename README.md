# FaceIDPop-up for Linux (howdy)

A Face ID–style popup for Linux: whenever `howdy` asks you to look at the camera
(typically for `sudo`), a small rounded card slides in near the top of the screen,
plays a 2.6-second "brackets → circle → rotate → checkmark" animation with the
classic unlock chime, then flies back off the top edge.

It is a **pure visual layer** on top of howdy. It does not authenticate anything
itself and it does not change how PAM decides.

![preview](assets/preview_combo.png)

---

## Features

- **2.62 s animation, 60 fps** — 157 frames indexed by real elapsed time
- **Transparent, click-through overlay** — no taskbar entry, never steals keyboard
  focus (so the password fallback prompt still receives your typing)
- **Sound aligned to the checkmark** — the chime starts exactly when the tick begins
  to draw, and the card will not retract until the chime has finished
- **Wayland-correct positioning** — the window covers the whole screen (Wayland
  ignores `move()`), and the frame is drawn at the wanted coordinates
- **Driven by PAM**, so it fires for `sudo` without touching the application
- **One-command install / uninstall**, with a PAM backup taken automatically

## Requirements

| Item | Notes |
|---|---|
| Linux | Wayland (KWin / GNOME / wlroots) or X11 |
| Python 3 + PyQt6 | `sudo apt install python3-pyqt6` |
| howdy | Working and enrolled: `sudo howdy test` must pass |
| `pam_exec.so` | Ships with PAM (`libpam-modules`), already present on Debian/Ubuntu |
| A graphical session | The hook needs `WAYLAND_DISPLAY` or `DISPLAY` of your user |

Audio playback uses whichever of `pw-play` / `paplay` / `ffplay` is available.

## Install

```bash
git clone https://github.com/<you>/FaceIDPop-up-For-Linux-howdy.git
cd FaceIDPop-up-For-Linux-howdy

./install.sh --dry-run        # show what would happen, write nothing
sudo ./install.sh             # copy program + assets, PAM untouched
```

Check the popup first — `--demo` uses the exact same pipeline as the real thing:

```bash
python3 /usr/local/bin/faceid_overlay.py --demo
```

If it looks right, wire it into PAM:

```bash
sudo -i                       # ⚠️ keep this root shell open, it is your escape hatch
# in another terminal:
sudo ./install.sh --pam
```

Then test:

```bash
sudo -k && sudo true
```

`sudo -k` drops the cached credential, so this really goes through howdy.

**If `sudo` hangs or authentication starts failing**, use the root shell you kept
open:

```bash
cp -a /root/sudo.pam.bak.faceid /etc/pam.d/sudo
```

Full removal:

```bash
sudo ./install.sh --uninstall
```

## What it does to PAM

`install.sh --pam` adds exactly two lines around the existing auth stack in
`/etc/pam.d/sudo`:

```
auth    optional   pam_exec.so quiet /usr/local/bin/faceid-hook start
@include common-auth
auth    optional   pam_exec.so quiet /usr/local/bin/faceid-hook stop
```

`optional` means the hook can never make authentication fail. The hook itself only
launches / signals the overlay. Nothing else in the PAM stack is touched, and the
login screen is not involved at all.

## Configuration

`faceid_overlay.py` (top of file):

```python
SCALE         = 0.425   # overall size, 1.0 = native 440x370
TOP_RATIO     = 0.05    # vertical position, fraction of screen height
SLIDE_MS      = 260     # fly-out duration
SOUND_TAIL_MS = 90      # keep the window a moment after the chime ends
END_PAUSE_MS  = 120     # pause on the checkmark before flying out
```

Animation timings live in `work/build_combo.py`:

```python
FACE_IN_MS  = 200    # static face
CUT_MS      = 40     # cross-fade that skips the source's wobble
CLOSE_MS    = 950    # brackets close into a circle
DISSOLVE_MS = 120    # dissolve into the Apple segment
APPLE_MS    = 1150   # 3D rotation -> circle -> checkmark
END_HOLD_MS = 180    # hold on the finished checkmark
```

After changing them, rebuild the frame sequence (~10 s):

```bash
python3 -m venv .venv
.venv/bin/pip install pillow rlottie-python
.venv/bin/python work/build_combo.py
```

`work/retime.py` regenerates `assets/new60.json` (the source animation retimed from
25 → 60 fps) from a Lottie file: `python3 work/retime.py path/to/animation.json`.

## How it works

1. `sudo` starts a PAM transaction. `pam_exec` runs `faceid-hook start` as *your*
   uid, which discovers the Wayland socket, launches the overlay with `setsid`
   (so PAM cleanup cannot kill it) and records a pidfile.
2. `common-auth` hands the camera work to howdy and blocks until it decides.
3. The overlay plays 157 PNG frames keyed to elapsed time, not to a fixed timer
   list — that is why the motion is smooth at 60 fps.
4. `faceid-hook stop` sends `SIGTERM`. The overlay retracts only after
   `check_start_ms + wav duration`, so a fast authentication cannot truncate the
   chime. It also retracts by itself if no signal ever arrives.

Design notes that cost real debugging time, in case you fork this:

- Wayland ignores `QWidget.move()`; a fullscreen window plus in-canvas coordinates
  is the only reliable way to position a client.
- `pam_exec` runs the hook with the *real* uid of the caller — do not add
  `seteuid`, or it becomes root and loses access to your Wayland socket.
- Animated WebP is a trap: ffmpeg's output is unreadable by ffprobe, and Pillow's
  frames come back with 0 ms duration (Qt then plays at 37 fps). PNG sequence +
  time index is the reliable route.
- Lottie files exported from Figma may contain `null` keyframe values; rlottie
  silently returns an empty animation for them.

## Limitations

- **The animation is unconditional.** `pam_exec` cannot see the result of the
  preceding auth module, so the checkmark is drawn even if howdy fails and you fall
  back to a password. Distinguishing success from failure would require reading
  `pam_howdy`'s journal entries — possible, but it makes the card wait on a circle
  while howdy times out, which felt worse in practice.
- Only `sudo` is wired by default. The lock screen (`/usr/lib/pam.d/kde`) can get
  the same two lines, but that path is untested here.
- howdy on a normal RGB camera does no liveness detection — a photo can pass. This
  project does not add any security; it only decorates the prompt.
- It needs a running graphical session. From a TTY or over SSH the hook finds no
  display and exits quietly.

## Assets

The animation, the visuals and the sound are recreated from Apple's Face ID
interface. Those designs belong to Apple; they are bundled here as a fan-made
demonstration for personal use only. This project is not affiliated with, or
endorsed by, Apple. No license or copyright claim is made over these assets —
replace the `assets/` directory if you need a clean-room build.

The Python and shell code is provided as-is, without any warranty.

---

## 中文说明

给 Linux 的 howdy 加一个 Face ID 风格的弹窗：`sudo` 触发扫脸时，屏幕上方会滑出一个小卡片，
播一段 2.6 秒的「方括号 → 变圆 → 旋转 → 打勾」动画，配一声解锁音效，然后整块向上飞出屏幕。

**它只是外观层**，不参与任何认证判断，也不会改变 PAM 的行为。

### 依赖

- Linux（Wayland 或 X11 均可）
- `python3-pyqt6`
- 已配置好并录过脸的 howdy（`sudo howdy test` 能过）
- `pam_exec.so`（Debian/Ubuntu 自带）
- 需要一个正在运行的图形会话

### 安装

```bash
./install.sh --dry-run      # 先看会做什么，不写任何文件
sudo ./install.sh           # 只装程序与素材，不动 PAM
python3 /usr/local/bin/faceid_overlay.py --demo   # 预览
sudo -i                     # ⚠️ 先留一个 root 终端当退路
sudo ./install.sh --pam     # 接进 /etc/pam.d/sudo
sudo -k && sudo true        # 实测
```

出问题就在那个 root 终端里恢复：

```bash
cp -a /root/sudo.pam.bak.faceid /etc/pam.d/sudo
```

完全卸载：`sudo ./install.sh --uninstall`

### 可调项

`faceid_overlay.py` 顶部：

```python
SCALE     = 0.425   # 整体大小，1.0 为原始 440x370
TOP_RATIO = 0.05    # 纵向位置（屏幕高度百分比）
SLIDE_MS  = 260     # 飞出时长
```

改动画节奏则看 `work/build_combo.py` 顶部的 `FACE_IN_MS` / `CUT_MS` / `CLOSE_MS` /
`APPLE_MS` 等，改完重跑它即可重新出帧（约 10 秒，需要 `pillow` 和 `rlottie-python`）。

### 原理

`pam_exec` 在 `common-auth` 前后各挂一个钩子：前面的负责用 `setsid` 拉起悬浮窗
（否则 PAM 收尾会把进程一起带走），后面的发 `SIGTERM`。悬浮窗铺满整屏再在画布内定位
——Wayland 下客户端无法自己摆窗口，`move()` 会被合成器忽略。收窗时间有下限
（`check_start_ms + 音效长度`），所以认证再快也不会把音效掐断。

### 已知限制

- **打勾是无条件的**：`pam_exec` 看不到上一个认证模块的结果，howdy 失败转密码时动画照样打勾。
  想做成功/失败区分得去读 journal 里的 `pam_howdy` 日志，但那样卡片要在空心圆上等 howdy 超时，实测更难受。
- 默认只接了 `sudo`，锁屏解锁（`/usr/lib/pam.d/kde`）可用同样两行接入，但未在此验证。
- 普通 RGB 摄像头的 howdy 没有活体检测，一张照片就能过。本项目不提供任何安全性。
- 只在图形会话里生效，TTY / SSH 下钩子找不到显示服务会直接退出。

### 素材

动画、画面与音效仿自 Apple 的 Face ID 界面，相关设计归 Apple 所有，此处仅作个人演示用途打包。
本项目与 Apple 无关联，也未获其认可。代码按现状提供，不附带任何担保。
