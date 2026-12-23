#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless"]
# ///
"""合成“查一个人”的示例：人物、机构、论文、图片和数据全部虚构，由随机数生成。

  uv run examples/batch-demo/make_demo.py 目录 [--lang zh|en]
  uv run skills/paper-lie-detector/scripts/batch.py check 目录
  python3 skills/paper-lie-detector/scripts/make_report.py 目录 [--lang zh|en]

这里只造 fetch 本该下载的东西；检查和出报告走的是真实流程。review.json 是对照线索写好的复核结果。
"""
import argparse
import csv
import json
import shutil
from pathlib import Path
from xml.sax.saxutils import escape

import cv2
import numpy as np

HERE = Path(__file__).parent


def micrograph(rng, cells=70, size=460):
    img = rng.normal(28, 5, (size, size)).astype(np.float32)
    for _ in range(cells):
        layer = np.zeros((size, size), np.float32)
        c = tuple(int(v) for v in rng.integers(0, size, 2))
        cv2.ellipse(layer, c, tuple(int(v) for v in rng.integers(7, 20, 2)), float(rng.uniform(0, 180)), 0, 360, float(rng.uniform(50, 170)), -1)
        for _ in range(3):
            cv2.circle(layer, (c[0] + int(rng.integers(-6, 7)), c[1] + int(rng.integers(-6, 7))), 2, float(rng.uniform(120, 230)), -1)
        img = np.maximum(img, cv2.GaussianBlur(layer, (0, 0), 1.6) + 20)
    return np.clip(img + rng.normal(0, 4, img.shape), 0, 255).astype(np.uint8)


def green(gray):
    g = gray.astype(np.float32)
    return np.dstack([g * 0.35, g, g * 0.25]).clip(0, 255).astype(np.uint8)


def sheet(panels):
    h, w = panels[0].shape[:2]
    out = np.full((h + 60, len(panels) * (w + 24) + 24, 3), 255, np.uint8)
    for i, p in enumerate(panels):
        x = 24 + i * (w + 24)
        out[44:44 + h, x:x + w] = p
        cv2.putText(out, "ABCD"[i], (x, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (0, 0, 0), 2, cv2.LINE_AA)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    ap.add_argument("--lang", choices=("zh", "en"), default="zh")
    a = ap.parse_args()
    out, zh = Path(a.out), a.lang == "zh"
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} 不是空目录")
    text = json.loads((HERE / f"papers.{a.lang}.json").read_text(encoding="utf-8"))
    rng = np.random.default_rng(2026)
    shared = micrograph(rng)
    turned = np.clip(cv2.flip(shared, 1).astype(np.float32) * 0.66 + 30 + rng.normal(0, 2, shared.shape), 0, 255).astype(np.uint8)
    control = micrograph(rng, 60)
    papers = []
    for i, p in enumerate(text["papers"], 1):
        pid = f"p{i:02d}"
        d = out / "papers" / pid
        d.mkdir(parents=True)
        plant, got = p.get("plant", ""), {"text": "", "images": 0, "data": 0, "notes": []}
        if p.get("full", True):
            (d / "img").mkdir()
            (d / "data").mkdir()
            figs = {}
            if "images" in p:
                rows = {"cross_a": [[green(micrograph(rng)), green(shared)]], "cross_b": [[green(turned), green(micrograph(rng, 55))]],
                        "shared_control": [[green(control), green(micrograph(rng, 50))], [green(control), green(micrograph(rng, 80))]]}.get(plant) or [[green(micrograph(rng, int(rng.integers(40, 90)))) for _ in range(2)] for _ in range(p["images"])]
                for k, r in enumerate(rows, 1):
                    cv2.imwrite(str(d / "img" / f"{pid}-g00{k}.jpg"), sheet(r), [cv2.IMWRITE_JPEG_QUALITY, 90])
                    figs[f"{pid}-g00{k}"] = (p.get("captions") or [text["caption"]] * len(rows))[k - 1]
            if plant == "offset":
                x = np.round(rng.normal(18.4, 2.6, 24), 2)
                y = np.round(x - 3.10, 2)
                y[[6, 17]] = np.round(rng.normal(15, 2, 2), 2)
                rows = [[k + 1, f"{u:.2f}", f"{v:.2f}"] for k, (u, v) in enumerate(zip(x, y))]
            elif plant == "uniform":  # 每日步数：真实的人会集中在几千步，这里是均匀随机数
                rows = [[k + 1, int(v), int(w)] for k, (v, w) in enumerate(zip(rng.uniform(0, 20000, 640), rng.normal(63, 9, 640)))]
            elif p.get("data"):
                rows = [[k + 1, f"{v:.1f}", f"{w:.1f}"] for k, (v, w) in enumerate(zip(rng.normal(42, 7, 60), rng.normal(39, 7, 60)))]
            else:
                rows = []
            if rows:
                with open(d / "data" / f"source_data_{pid}.csv", "w", newline="", encoding="utf-8") as f:
                    csv.writer(f).writerows([p["columns"], *rows])
            fig = "".join(f'<fig><label>{text["figure"]} {k}</label><caption><p>{escape(c)}</p></caption><graphic xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="{s}"/></fig>' for k, (s, c) in enumerate(figs.items(), 1))
            table = ""
            if t := p.get("table"):
                table = f'<table-wrap><label>{text["table"]} 1</label><table>' + "".join("<tr>" + "".join(f"<td>{escape(c)}</td>" for c in r) + "</tr>" for r in t) + "</table></table-wrap>"
            (d / "paper.xml").write_text(f'<article><body>{"".join(f"<p>{escape(x)}</p>" for x in [text["body"], *p.get("body", [])])}{fig}{table}</body></article>', encoding="utf-8")
            got.update(text="arxiv" if p.get("source") == "arxiv" else "xml", images=len(figs), data=int(bool(rows)))
        papers.append({"id": pid, "title": p["title"], "doi": "", "pmid": "", "pmcid": "", "arxiv": "", "arxiv_note": p.get("arxiv_note", ""), "year": p["year"], "journal": p["journal"],
                       "matches": p.get("matches", ["orcid"]), "versions": [], "notices": p.get("notices", []), "got": got})
    meta = {"subject": {"kind": "person", "name": text["name"], "org": text["org"], "orcid": "", "openalex": "", "ror": ""}, "date": "2026-12-22", "found": len(papers) + 5, "total_estimate": len(papers) + 5,
            "with_notices": sum(bool(p["notices"]) for p in papers), "rule": "person", "max": 60, "years": [None, None], "sources": text["sources"], "same_name_records": [], "same_name_total": 0,
            "arxiv_unconfirmed": [], "arxiv_unconfirmed_total": 3, "papers": papers}
    (out / "papers.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    shutil.copy(HERE / f"review.{a.lang}.json", out / "review.json") if (HERE / f"review.{a.lang}.json").exists() else None
    print(f"{len(papers)} 篇 -> {out}")


if __name__ == "__main__":
    main()
