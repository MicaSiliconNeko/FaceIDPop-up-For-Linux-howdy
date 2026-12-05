#!/usr/bin/python3
"""Face ID 风格扫脸悬浮窗。

Wayland 下客户端无法自行摆放窗口，所以这里铺一张全屏透明画布，
再把动画画在画布内的指定坐标上 —— 这样位置才真正可控。

用法:
  faceid_overlay.py --demo     预览，效果与真实一致
  faceid_overlay.py            PAM 钩子拉起；播完自己飞出，收到 SIGTERM 会等音效放完再飞出

资源查找顺序:
  $FACEID_ASSETS  →  /usr/local/share/faceid  →  脚本同目录下的 assets/
"""
import atexit
import json
import os
import shutil
import signal
import subprocess
import sys
import wave
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer, QElapsedTimer
from PyQt6.QtGui import QPixmap, QGuiApplication, QPainter
from PyQt6.QtWidgets import QApplication, QWidget

FPS = 60
# 优先使用合成版帧序列（新动画 0.5s + Apple 扫描），没有则退回 Apple 原始帧
FRAME_SETS = ("frames_combo", "frames")
SOUND_DELAY_MS = 2300   # 音效延迟的兜底值，正常由 meta.json 的 check_start_ms 覆盖
SOUND_TAIL_MS = 90      # 音效播完后再留一点余量才收窗
END_PAUSE_MS = 120      # 打勾后停留多久
SLIDE_MS = 260       # 向上飞出屏幕的时长
TOP_RATIO = 0.05     # 纵向位置：屏幕高度的 5%
SCALE = 0.425        # 整体缩放（0.85 的一半）


def wav_ms(path: Path, fallback: int = 900) -> int:
    """WAV 的真实时长（毫秒）。用来算「音效播完之前不许收窗」。"""
    try:
        with wave.open(str(path)) as f:
            rate = f.getframerate()
            if rate <= 0:
                return fallback
            return int(f.getnframes() * 1000 / rate)
    except (OSError, EOFError, wave.Error):
        return fallback


def drop_pidfile():
    """退出时清掉 hook 写的 pidfile，让下一次扫脸能重新开窗。"""
    p = os.environ.get("FACEID_PIDFILE")
    if not p:
        return
    try:
        if Path(p).read_text().strip() == str(os.getpid()):
            Path(p).unlink()
    except (OSError, ValueError):
        pass



def find_assets() -> Path:
    here = Path(__file__).resolve().parent
    for cand in (
        Path(os.environ.get("FACEID_ASSETS", "")),
        here / "assets",                # 源码目录优先，便于本地预览
        here,
        Path("/usr/local/share/faceid"),  # 安装后的系统位置
    ):
        if cand and any((cand / d).is_dir() for d in FRAME_SETS):
            return cand
    raise SystemExit("找不到帧目录，可用 FACEID_ASSETS 指定")


class FaceIDOverlay(QWidget):
    def __init__(self, assets: Path):
        super().__init__()
        self.frames_dir = next(assets / d for d in FRAME_SETS if (assets / d).is_dir())
        self.end_frame = len(list(self.frames_dir.glob("*.png"))) - 1
        # 合成脚本会写 meta.json：音效对齐点 + "打勾"起始帧
        self.sound_delay = SOUND_DELAY_MS
        meta = self.frames_dir.parent / "meta.json"
        if meta.is_file():
            try:
                m = json.loads(meta.read_text())
                self.sound_delay = int(m.get("check_start_ms", SOUND_DELAY_MS))
            except (ValueError, OSError):
                pass
        self.cache: dict[int, QPixmap] = {}

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self.idx = 0
        self.pos = (0, 0)
        self.slide = 0.0
        self.done = False
        self.sound_played = False

        self.clock = QElapsedTimer()
        self.age = QElapsedTimer()           # 窗口存活时长，play() 起不再重置

        self.play_timer = QTimer(self)
        self.play_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.play_timer.timeout.connect(self._tick)

        self.slide_timer = QTimer(self)
        self.slide_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.slide_timer.timeout.connect(self._slide_tick)
        self.slide_clock = QElapsedTimer()
        self.slide_from = 0.0
        self.slide_to = 0.0

        self.wav = assets / "unlock.wav"
        self.sound_proc: subprocess.Popen | None = None
        # 音效开始时间 + 音效本身长度 = 最早允许收窗的时刻
        # PAM 认证常常 1~2 秒就返回了，比动画还短，不设这个下限就会把音效切断
        self.min_life_ms = self.sound_delay + wav_ms(self.wav) + SOUND_TAIL_MS
        self.pending = False
        atexit.register(drop_pidfile)

    # ---------- 帧 ----------
    def frame_pixmap(self, i: int) -> QPixmap:
        i = max(0, min(i, self.end_frame))
        pix = self.cache.get(i)
        if pix is None:
            pix = QPixmap(str(self.frames_dir / f"{i:03d}.png"))
            if SCALE != 1.0 and not pix.isNull():
                pix = pix.scaled(
                    int(pix.width() * SCALE), int(pix.height() * SCALE),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            if len(self.cache) > 40:
                self.cache.clear()
            self.cache[i] = pix
        return pix

    # ---------- 布局 ----------
    def _layout(self):
        geo = QGuiApplication.primaryScreen().geometry()
        # 窗口铺满整屏：Wayland 会把它摆在 0,0，绘制坐标因此等同屏幕坐标
        self.setGeometry(geo)
        frame = self.frame_pixmap(0)
        self.pos = (
            (geo.width() - frame.width()) // 2,
            int(geo.height() * TOP_RATIO),
        )

    def showEvent(self, ev):
        super().showEvent(ev)
        self._layout()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        pix = self.frame_pixmap(self.idx)
        p.drawPixmap(int(self.pos[0]), int(self.pos[1] + self.slide), pix)
        p.end()

    # ---------- 播放 ----------
    def play(self):
        self.idx = 0
        self.update()
        QTimer.singleShot(self.sound_delay, self._play_sound_once)
        self.clock.start()
        self.age.start()
        self.play_timer.start(8)
        # 自己收尾：不等任何信号，播完 + 音效放完就走
        play_ms = self.end_frame * 1000 // FPS + END_PAUSE_MS
        QTimer.singleShot(max(play_ms, self.min_life_ms), self.close_gracefully)

    def _tick(self):
        i = int(self.clock.elapsed() * FPS / 1000)
        if i >= self.end_frame:
            i = self.end_frame
            self.play_timer.stop()
        if i != self.idx:
            self.idx = i
            self.update()

    # ---------- 向上飞出 ----------
    def close_gracefully(self):
        """停止请求。

        如果此刻音效还没播完，不立刻收窗 —— 先排一个定时器，等音效结束再飞出去。
        否则 PAM 认证一返回，那声"叮"就被掐断了。
        """
        if self.done or self.pending:
            return
        if not self.age.isValid():
            self.age.start()
        left = self.min_life_ms - self.age.elapsed()
        if left > 0:
            self.pending = True
            QTimer.singleShot(int(left), self._begin_slide)
            return
        self._begin_slide()

    def _begin_slide(self):
        if self.done:
            return
        self.done = True
        self.pending = False
        self.play_timer.stop()
        self.stop_sound()
        # 目标：整块移出屏幕上边缘（内容顶端 40px 余量）
        frame = self.frame_pixmap(self.idx)
        self.slide_from = 0.0
        self.slide_to = -(self.pos[1] + frame.height() + 40)
        self.slide_clock.start()
        self.slide_timer.start(8)

    def _slide_tick(self):
        t = min(self.slide_clock.elapsed() / SLIDE_MS, 1.0)
        k = t * t * t                      # ease-in：先慢后快，像被抽走
        self.slide = self.slide_from + (self.slide_to - self.slide_from) * k
        self.update()
        if t >= 1.0:
            self.slide_timer.stop()
            self.close()
            app = QApplication.instance()
            if app:
                app.quit()

    # ---------- 音效 ----------
    def _play_sound_once(self):
        if self.sound_played:
            return
        self.sound_played = True
        self.play_sound()

    def play_sound(self):
        if not self.wav.is_file():
            return
        for cmd in (
            ["pw-play", str(self.wav)],
            ["paplay", str(self.wav)],
            ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", str(self.wav)],
        ):
            if shutil.which(cmd[0]):
                try:
                    self.sound_proc = subprocess.Popen(
                        cmd,
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    return
                except OSError:
                    continue

    def stop_sound(self):
        proc = self.sound_proc
        if proc and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass


def main():
    demo = "--demo" in sys.argv
    app = QApplication([a for a in sys.argv if not a.startswith("--")])

    w = FaceIDOverlay(find_assets())
    w.show()                    # 尺寸已等于屏幕，合成器只能放在 0,0
    w.play()

    # 钩子只会发 TERM；USR1/USR2 留着，以后想接认证结果时可以直接用
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGUSR1, signal.SIGUSR2):
        signal.signal(sig, lambda *_: w.close_gracefully())

    if not demo:
        QTimer.singleShot(25000, w.close)      # 兜底，别留僵尸窗口

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
