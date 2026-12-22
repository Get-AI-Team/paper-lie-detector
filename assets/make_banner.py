#!/usr/bin/env python3
"""生成 README 横幅和网站的社交分享图（后者需要 rsvg-convert）：一条测谎曲线，先是一次小抖动（手滑），再是持续的剧烈波动（造假）。"""
import math
import random
import subprocess
from pathlib import Path

W, H, Y = 1280, 400, 268
SLATE, MINT, CORAL = "#5E6A76", "#42C8A8", "#F06B62"
rnd = random.Random(4)


def trace(x0, x1, amp):
    pts, x = [], x0
    while x <= x1:
        pts.append(f"{x:.1f},{Y - amp(x):.1f}")
        x += 2
    return " ".join(pts)


def calm(x):
    return 2.2 * math.sin(x / 9) + 1.4 * math.sin(x / 3.7)


def blip(x):
    return calm(x) + 46 * math.exp(-((x - 430) / 9) ** 2) - 20 * math.exp(-((x - 452) / 9) ** 2)


phase = [rnd.uniform(0, 6) for _ in range(4)]


def storm(x):
    env = min(1, (x - 760) / 50, (1130 - x) / 50)
    return calm(x) + max(0, env) * (52 * math.sin(x / 5.2 + phase[0]) * math.sin(x / 37 + phase[1]) + 30 * math.sin(x / 3.1 + phase[2]))


def svg(title, sub, oops, fraud):
    line = 'fill="none" stroke-width="3.5" stroke-linejoin="round" stroke-linecap="round"'
    grid = "".join(f'<path d="M0 {y}H{W}"/>' for y in range(196, 360, 24)) + "".join(f'<path d="M{x} 184V352"/>' for x in range(40, W, 40))
    font = 'font-family="-apple-system,BlinkMacSystemFont,PingFang SC,Microsoft YaHei,Noto Sans CJK SC,Segoe UI,sans-serif"'
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" role="img" aria-label="{title} — {sub}">
<rect width="{W}" height="{H}" rx="20" fill="#F6F8F8"/>
<g stroke="#E1E7E7" stroke-width="1">{grid}</g>
<g {font}>
<text x="64" y="98" font-size="58" font-weight="700" fill="#2B333B">{title}</text>
<text x="64" y="146" font-size="28" fill="{SLATE}">{sub}</text>
<text x="430" y="206" font-size="22" font-weight="600" fill="#1E8C73" text-anchor="middle">{oops}</text>
<text x="945" y="180" font-size="22" font-weight="600" fill="#C9433A" text-anchor="middle">{fraud}</text>
<text x="1216" y="98" font-size="20" fill="{SLATE}" text-anchor="end">by Get Run</text>
</g>
<polyline {line} stroke="{SLATE}" points="{trace(0, 400, calm)}"/>
<polyline {line} stroke="{MINT}" points="{trace(400, 480, blip)}"/>
<polyline {line} stroke="{SLATE}" points="{trace(480, 760, calm)}"/>
<polyline {line} stroke="{CORAL}" points="{trace(760, 1130, storm)}"/>
<polyline {line} stroke="{SLATE}" points="{trace(1130, W, calm)}"/>
</svg>
'''


here = Path(__file__).parent
(here / "banner.svg").write_text(svg("论文测谎仪", "一个 skill，检查学术不端", "手滑", "手滑解释不了"), encoding="utf-8")
(here / "banner.en.svg").write_text(svg("Paper Lie Detector", "One skill to check for research misconduct", "a slip", "not a slip"), encoding="utf-8")

# 分享图 1200×630：同一幅画面，放在更高的画布中央
for name, src in (("og.png", "banner.svg"), ("og.en.png", "banner.en.svg")):
    art = (here / src).read_text(encoding="utf-8").replace("<svg ", f'<svg y="{(672 - H) // 2}" width="{W}" height="{H}" ', 1)
    page = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} 672"><rect width="{W}" height="672" fill="#F6F8F8"/>{art}</svg>'
    subprocess.run(["rsvg-convert", "-w", "1200", "-h", "630", "-o", str(here.parent / "site/img" / name)], input=page.encode(), check=True)
