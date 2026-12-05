#!/usr/bin/env python3
"""把 animation Face ID 的 25fps 时间轴重映射到 60fps。

Lottie 的关键帧时间以「动画帧号」为单位，rlottie 只能按整数帧渲染。
把 fr 从 25 提到 60、同时把所有关键帧时间与 ip/op 按 2.4 倍放大，
动画总时长不变，但 rlottie 会在原关键帧之间做真正的插值 —— 于是能渲染出
真正的 60fps 画面，而不是把 25fps 的帧重复两三次。

输出: assets/new60.json
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
DST = HERE / "assets" / "new60.json"
# 用法: python3 work/retime.py [源动画.json]
# 不给参数就用 assets/animation-face-id.json
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "assets" / "animation-face-id.json"

OLD_FR = 25
NEW_FR = 60
K = NEW_FR / OLD_FR          # 2.4

KEYFRAME_TIME_KEYS = {"t"}


def scale_times(obj, k):
    if isinstance(obj, dict):
        for key, val in list(obj.items()):
            if key in KEYFRAME_TIME_KEYS and isinstance(val, (int, float)):
                obj[key] = round(val * k, 4)
            else:
                scale_times(val, k)
    elif isinstance(obj, list):
        for item in obj:
            scale_times(item, k)


def main():
    data = json.loads(SRC.read_text())

    scale_times(data, K)

    for layer in data.get("layers", []):
        for key in ("ip", "op", "st"):
            if isinstance(layer.get(key), (int, float)):
                layer[key] = round(layer[key] * K, 4)
    for asset in data.get("assets", []):
        for key in ("ip", "op", "st"):
            if isinstance(asset.get(key), (int, float)):
                asset[key] = round(asset[key] * K, 4)

    for key in ("ip", "op"):
        if isinstance(data.get(key), (int, float)):
            data[key] = round(data[key] * K, 4)
    data["fr"] = NEW_FR

    DST.write_text(json.dumps(data))
    print(f"写入 {DST}  fr={data['fr']}  op={data['op']}  总帧数≈{int(data['op'])}")


if __name__ == "__main__":
    main()
