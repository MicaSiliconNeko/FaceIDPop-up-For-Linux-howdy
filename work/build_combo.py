#!/usr/bin/env python3
"""Face ID 扫脸动画拼接器 v6。

用户要求：人脸不要"晃"，直接衔接到变圆；音效对齐开始打勾。

  A1  人脸静止展示（0.20s）
  A2  40ms 叠化，跳过中间"晃动"段
  A3  方括号向内收 → 合拢成圆、人脸淡出（0.95s）
  B   120ms 溶解到 Apple 第 28 帧
  C   Apple 28..120 全播（3D 旋转 → 收敛 → 打勾，1.15s）
  D   停在打勾 0.18s

同时写出 assets/meta.json，check_start_ms 供播放器对齐音效。
输出: assets/frames_combo/*.png (440x370, 60fps)
"""
import json
import shutil
from pathlib import Path

import rlottie_python as lottie
from PIL import Image

HERE = Path(__file__).resolve().parent.parent
ASSETS = HERE / "assets"
SRC_APPLE = ASSETS / "frames"
SRC_NEW = ASSETS / "new60.json"   # 已由 retime.py 重映射到 60fps
OUT = ASSETS / "frames_combo"

FPS = 60
PLATE = (75, 40, 364, 329)
PCX, PCY = 220, 184
GREEN = (166, 248, 151)

FACE_IN_MS = 200        # A1 人脸静止展示（原 380，加快）
CUT_MS = 40             # A2 叠化
CLOSE_MS = 950          # A3 合拢成圆 + 人脸淡出（原 1400，加快）
DISSOLVE_MS = 120       # B
APPLE_MS = 1150         # C（原 1550，再压一点）
END_HOLD_MS = 180       # D

FACE_SIZE = 174
CIRCLE_D = 140
# 以下帧号都是 60fps 时间轴（原 25fps 帧号 × 2.4）
SRC_FPS = 60
FACE_INTRO_END = 105    # 原 44 帧 —— 人脸静止段结束
CLOSE_FROM = 154        # 原 64 帧 —— 方括号开始合拢
SHRINK_DONE = 211       # 原 88 帧 —— 圆已成形
FACE_END = 278          # 原 116 帧 —— 人脸淡出（勾从原 118 帧才开始）
APPLE_FROM, APPLE_TO = 28, 120
CHECK_START_SRC = 70    # Apple 里勾开始画的帧


def plate_base() -> Image.Image:
    im = Image.open(SRC_APPLE / "028.png").convert("RGBA")
    px = im.load()
    for y in range(im.height):
        for x in range(im.width):
            px[x, y] = (0, 0, 0, px[x, y][3])
    return im


def recolor(im: Image.Image) -> Image.Image:
    px = im.load()
    for y in range(im.height):
        for x in range(im.width):
            a = px[x, y][3]
            if a:
                px[x, y] = (GREEN[0], GREEN[1], GREEN[2], a)
    return im


def paste_center(canvas: Image.Image, art: Image.Image):
    canvas.alpha_composite(art, (PCX - art.width // 2, PCY - art.height // 2))


def resample(src: list[Image.Image], ms: int) -> list[Image.Image]:
    n_out = max(1, int(ms / 1000 * FPS))
    n = len(src)
    if n == 1:
        return [src[0]] * n_out
    out = []
    for i in range(n_out):
        pos = i * (n - 1) / (n_out - 1)
        lo = int(pos)
        hi = min(lo + 1, n - 1)
        f = pos - lo
        out.append(src[lo] if f < 0.02 else Image.blend(src[lo], src[hi], f))
    return out


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    base = plate_base()
    anim = lottie.LottieAnimation(str(SRC_NEW))
    BIG = 600
    box = recolor(anim.render_pillow_frame(frame_num=0, width=BIG, height=BIG).convert("RGBA")).getbbox()

    def render(i: int) -> Image.Image:
        im = anim.render_pillow_frame(frame_num=i, width=BIG, height=BIG).convert("RGBA")
        return recolor(im).crop(box)

    # ---- A1 开场：0..44 帧画面是静止的，直接定格 ----
    art0 = render(FACE_INTRO_END).resize((FACE_SIZE, FACE_SIZE), Image.LANCZOS)
    intro_frames = []
    for _ in range(max(1, int(FACE_IN_MS / 1000 * FPS))):
        canvas = base.copy()
        paste_center(canvas, art0)
        intro_frames.append(canvas)

    # ---- A2 跳过晃动：从第 12 帧叠化到第 76 帧 ----
    close0 = render(CLOSE_FROM).resize((FACE_SIZE, FACE_SIZE), Image.LANCZOS)
    n_cut = max(1, int(CUT_MS / 1000 * FPS))
    cut_frames = []
    for k in range(1, n_cut + 1):
        canvas = base.copy()
        paste_center(canvas, Image.blend(art0, close0, k / n_cut))
        cut_frames.append(canvas)

    # ---- A3 合拢成圆 ----
    close_frames = []
    n_close = max(1, int(CLOSE_MS / 1000 * FPS))
    span = FACE_END - CLOSE_FROM
    for k in range(n_close):
        t = k / max(1, n_close - 1)
        src_i = CLOSE_FROM + t * span
        lo = int(src_i)
        hi = min(lo + 1, FACE_END)
        f = src_i - lo
        # 只在"合拢"那段缩小，圆成形后保持 140
        ts = min(1.0, max(0.0, (src_i - CLOSE_FROM) / max(1, SHRINK_DONE - CLOSE_FROM)))
        size = int(FACE_SIZE + (CIRCLE_D - FACE_SIZE) * ts)
        art = render(lo).resize((size, size), Image.LANCZOS)
        if f > 0.02:
            art = Image.blend(art, render(hi).resize((size, size), Image.LANCZOS), f)
        canvas = base.copy()
        paste_center(canvas, art)
        close_frames.append(canvas)

    face_frames = intro_frames + cut_frames + close_frames

    # ---- B 溶解到 Apple ----
    apple_start = Image.open(SRC_APPLE / f"{APPLE_FROM:03d}.png").convert("RGBA")
    n_dis = max(1, int(DISSOLVE_MS / 1000 * FPS))
    dissolve = [Image.blend(face_frames[-1], apple_start, k / n_dis) for k in range(1, n_dis + 1)]

    # ---- C Apple 完整段 ----
    apple = [Image.open(SRC_APPLE / f"{i:03d}.png").convert("RGBA")
             for i in range(APPLE_FROM + 1, APPLE_TO + 1)]
    apple = resample(apple, APPLE_MS)

    # ---- D 收尾 ----
    hold = [apple[-1]] * max(1, int(END_HOLD_MS / 1000 * FPS))

    frames = face_frames + dissolve + apple + hold
    for i, im in enumerate(frames):
        im.save(OUT / f"{i:03d}.png", optimize=True)

    # 音效对齐点 / 打勾起始帧 = 进入 Apple 段的时间 + 勾开始画的位置
    n_before = len(face_frames) + len(dissolve)
    before_apple_ms = n_before / FPS * 1000
    frac = (CHECK_START_SRC - APPLE_FROM - 1) / max(1, (APPLE_TO - APPLE_FROM - 1))
    check_ms = int(before_apple_ms + frac * APPLE_MS)
    (ASSETS / "meta.json").write_text(json.dumps({
        "check_start_ms": check_ms,
        "total_frames": len(frames),
    }, indent=2))

    print(f"合成完成：{len(frames)} 帧 / {len(frames)/FPS:.2f}s")
    print(f"  A1 {len(intro_frames)}  A2 {len(cut_frames)}  A3 {len(close_frames)}"
          f"  B {len(dissolve)}  C {len(apple)}  D {len(hold)}")
    print(f"  meta.json: check_start_ms = {check_ms}")


if __name__ == "__main__":
    main()
