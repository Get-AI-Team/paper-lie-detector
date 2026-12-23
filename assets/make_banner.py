#!/usr/bin/env python3
"""生成 README 横幅和网站的社交分享图（后者需要 rsvg-convert）：一排方格是一个人的论文，指针在有问题的地方跳动。"""
import math
import subprocess
from pathlib import Path

W, H, Y, TOP = 1280, 440, 352, 222
INK, MUTE, LINE = "#14191d", "#5b6770", "#7b8790"
FAB, FAL, UNC, ERR = "#b4231a", "#dd6b20", "#a88a12", "#3f7fa6"
N, PITCH = 40, W / 40
FLAGS = {4: (ERR, 10, 12), 11: (FAL, 40, 34), 18: (UNC, 20, 18), 26: (FAB, 64, 62), 34: (FAL, 40, 34)}  # 第几格: 颜色、幅度、宽度


def wave(x):
    y = 1.9 * math.sin(x / 10) + 1.2 * math.sin(x / 4.1)
    for i, (color, power, wide) in FLAGS.items():
        d = x - (i + .5) * PITCH
        y += power * math.exp(-(d / wide) ** 2) * (math.sin(x / 4.6) if color == FAB else math.cos(d / 5.2))
    return y


def path(x0, x1, color):
    pts = " ".join(f"{x0 + k * 1.5:.1f},{Y - wave(x0 + k * 1.5):.1f}" for k in range(int((x1 - x0) / 1.5) + 2))
    return f'<polyline fill="none" stroke="{color}" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round" points="{pts}"/>'


def svg(title, sub, labels):
    sans = 'font-family="-apple-system,BlinkMacSystemFont,PingFang SC,Microsoft YaHei,Noto Sans CJK SC,Segoe UI,sans-serif"'
    serif = 'font-family="Songti SC,Noto Serif CJK SC,Source Serif 4,Georgia,serif"'
    out, x = [], 0
    for i in range(N):
        out.append(f'<rect x="{i * PITCH + 2:.1f}" y="{TOP}" width="{PITCH - 4:.1f}" height="30" rx="3" fill="{FLAGS[i][0] if i in FLAGS else "#e4e9ea"}"/>')
    for i, (color, power, wide) in FLAGS.items():
        m = (i + .5) * PITCH
        out += [path(x, m - wide * 1.7, LINE), path(m - wide * 1.7, m + wide * 1.7, color)]
        x = m + wide * 1.7
        if color in labels:
            out.append(f'<text {sans} x="{m:.1f}" y="{TOP - 14}" font-size="17" font-weight="600" fill="{color}" text-anchor="middle">{labels[color]}</text>')
    out.append(path(x, W, LINE))
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" role="img" aria-label="{title}: {sub}">
<rect width="{W}" height="{H}" rx="20" fill="#f5f7f7"/>
<text {serif} x="64" y="108" font-size="60" font-weight="600" fill="{INK}">{sub}</text>
<text {sans} x="66" y="154" font-size="24" fill="{MUTE}">{title}</text>
<text {sans} x="1216" y="154" font-size="20" fill="{MUTE}" text-anchor="end">by Get Run</text>
{"".join(out)}
</svg>
'''


here = Path(__file__).parent
(here / "banner.svg").write_text(svg("论文测谎仪", "输入一个名字，一键排查学术不端", {FAB: "疑似伪造", FAL: "疑似篡改", UNC: "存疑"}), encoding="utf-8")
(here / "banner.en.svg").write_text(svg("Paper Lie Detector", "One name. Their open papers, checked.", {FAB: "suspected fabrication", FAL: "suspected falsification", UNC: "unresolved"}), encoding="utf-8")

# 分享图 1200×630：同一幅画面，放在更高的画布中央
for name, src in (("og.png", "banner.svg"), ("og.en.png", "banner.en.svg")):
    art = (here / src).read_text(encoding="utf-8").replace("<svg ", f'<svg y="{(672 - H) // 2}" width="{W}" height="{H}" ', 1)
    page = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} 672"><rect width="{W}" height="672" fill="#f5f7f7"/>{art}</svg>'
    subprocess.run(["rsvg-convert", "-w", "1200", "-h", "630", "-o", str(here.parent / "site/img" / name)], input=page.encode(), check=True)
