#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless"]
# ///
"""生成示例用的图片和数据。全部由随机数合成，没有任何真实实验。用法：uv run make_demo.py"""
import csv
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).parent
rng = np.random.default_rng(17)


def micrograph(size=420, cells=70):
    """合成一张像荧光显微照片的图。"""
    img = rng.normal(28, 5, (size, size)).astype(np.float32)
    for _ in range(cells):
        layer = np.zeros((size, size), np.float32)
        c = tuple(int(v) for v in rng.integers(0, size, 2))
        ax = tuple(int(v) for v in rng.integers(7, 20, 2))
        cv2.ellipse(layer, c, ax, float(rng.uniform(0, 180)), 0, 360, float(rng.uniform(50, 170)), -1)
        for _ in range(3):
            cv2.circle(layer, (c[0] + int(rng.integers(-6, 7)), c[1] + int(rng.integers(-6, 7))), 2, float(rng.uniform(120, 230)), -1)
        img = np.maximum(img, cv2.GaussianBlur(layer, (0, 0), 1.6) + 20)
    return np.clip(img + rng.normal(0, 4, img.shape), 0, 255).astype(np.uint8)


def sheet(panels, cols=2, pad=26):
    h, w = panels[0][1].shape
    rows = -(-len(panels) // cols)
    out = np.full((rows * (h + pad * 2), cols * (w + pad) + pad), 255, np.uint8)
    for i, (label, p) in enumerate(panels):
        y, x = (i // cols) * (h + pad * 2) + pad * 2 - 8, (i % cols) * (w + pad) + pad
        out[y:y + h, x:x + w] = p
        cv2.putText(out, label, (x, y - 9), cv2.FONT_HERSHEY_SIMPLEX, 0.75, 0, 2, cv2.LINE_AA)
    return out


control24 = micrograph()
# 问题一：D 其实是 A 左右翻转、再压低对比度
fake = np.clip(cv2.flip(control24, 1).astype(np.float32) * 0.62 + 34 + rng.normal(0, 2, control24.shape), 0, 255).astype(np.uint8)
cv2.imwrite(str(HERE / "fig2.png"), sheet([("A", control24), ("B", micrograph(cells=48)), ("C", micrograph()), ("D", fake)]))
# 正常情况：图 3A 与图 2A 是同一张照片，图注里写明了
cv2.imwrite(str(HERE / "fig3.png"), sheet([("A", control24), ("B", micrograph(cells=55))]))

n = 20
crp_control = np.round(rng.normal(18.4, 2.6, n), 2)
crp_treated = np.round(crp_control - 3.10, 2)  # 问题二：号称独立的两组动物，差值几乎处处相同
crp_treated[[6, 13]] = np.round(rng.normal(15.0, 2.0, 2), 2)
liver_mg = np.round(rng.normal(1312, 96, n)).astype(int)
with open(HERE / "table_s1.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["序号", "对照组CRP_mg/L", "给药组CRP_mg/L", "给药组肝重_mg", "给药组肝重_g"])
    for i in range(n):
        w.writerow([i + 1, f"{crp_control[i]:.2f}", f"{crp_treated[i]:.2f}", liver_mg[i], f"{liver_mg[i] / 1000:.3f}"])
print("对照 %.2f±%.2f  给药 %.2f±%.2f" % (crp_control.mean(), crp_control.std(ddof=1), crp_treated.mean(), crp_treated.std(ddof=1)))
