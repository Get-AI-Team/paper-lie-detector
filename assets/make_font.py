#!/usr/bin/env python3
"""给网站标题做一个只含用到的字的字体（思源宋体 Noto Serif SC 600，SIL OFL 许可）。改了标题之后重跑一次。"""
import html
import re
import urllib.parse
import urllib.request
from pathlib import Path

SITE = Path(__file__).parents[1] / "site"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/130.0 Safari/537.36"}  # 决定 Google Fonts 给 woff2


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40).read()


chars = {chr(c) for c in range(32, 127)}
for page in ("index.html", "en/index.html"):
    for h in re.findall(r"<h[123][^>]*>(.*?)</h[123]>", (SITE / page).read_text(encoding="utf-8"), re.S):
        chars |= set(html.unescape(re.sub(r"<[^>]+>", "", h)))
css = get("https://fonts.googleapis.com/css2?family=Noto+Serif+SC:wght@600&text=" + urllib.parse.quote("".join(sorted(chars - {"\n"})))).decode()
urls = re.findall(r"url\((https://fonts\.gstatic\.com/[^)]+)\)", css)
assert len(urls) == 1 and "woff2" in css, css[:400]
out = SITE / "fonts/heading.woff2"
out.parent.mkdir(exist_ok=True)
out.write_bytes(get(urls[0]))
print(len(chars), "个字", out.stat().st_size, "字节")
