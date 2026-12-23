#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless", "pypdfium2"]
# ///
"""找出论文图片里重复使用的区域，包括翻转、旋转、缩放、调过对比度的。

用法：uv run find_duplicates.py 论文.pdf [图1.png 图2.png ...] --out 输出目录
没有 uv：pip install numpy opencv-python-headless pypdfium2 后用 python 运行。

PDF 会先导出内嵌的位图。每处匹配都会生成一张对照图，必须用眼睛看过才能下结论。
输出 JSON。likely_chart 表示匹配区域多半是坐标轴、图例或示意图，不是照片。
texture 是只看照片纹理的相关性：接近 1 是同一张照片，接近 0 多半只是排版相似。
transform 说明 a 要经过什么操作才能变成 b：左右翻转、旋转角度、缩放、对比度倍数（1 为没变）。
"""
import argparse
import json
import math
from itertools import combinations
from pathlib import Path

import cv2
import numpy as np

MIN_INLIERS = 14    # 几何上一致的匹配点下限
MIN_NCC = 0.80      # 对齐之后的像素相关性下限
MAX_SIDE = 1600


def from_pdf(path, out, copies):
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    files, seen = [], {}
    pdf = pdfium.PdfDocument(path)
    for pno, page in enumerate(pdf, 1):
        k = 0
        for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE]):
            try:
                img = obj.get_bitmap(render=False).to_numpy()
            except Exception:  # 个别编码 pdfium 解不了，跳过并继续
                continue
            if min(img.shape[:2]) < 80:
                continue
            key = (img.shape, hash(img.tobytes()))
            if key in seen:  # 逐像素相同：可能是页眉 logo，也可能是同一张图用了两次
                copies.append({"image": seen[key], "also_on_page": pno})
                continue
            k += 1
            f = out / f"{Path(path).stem}_p{pno}_img{k}.png"
            seen[key] = f.name
            if img.ndim == 3 and img.shape[2] == 1:
                img = img[:, :, 0]
            write(f, img)
            files.append(f)
    return files


def write(path, img):
    ok, buf = cv2.imencode(".png", img)
    if ok:
        Path(path).write_bytes(buf.tobytes())


def load(path):
    img = cv2.imdecode(np.frombuffer(Path(path).read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return None
    s = min(1.0, MAX_SIDE / max(img.shape[:2]))
    if min(img.shape[:2]) * s < 300:
        s = min(3.0, 300 / min(img.shape[:2]))
    img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    return {"name": Path(path).name, "bgr": img, "gray": cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), "scale": s}


SIFT = cv2.SIFT_create(nfeatures=6000, contrastThreshold=0.02)


def features(gray):
    kp, desc = SIFT.detectAndCompute(gray, None)
    pts = np.array([k.pt for k in kp], np.float32).reshape(-1, 2)
    return pts, desc


def flip_pts(pts, w):
    out = pts.copy()
    out[:, 0] = w - 1 - out[:, 0]
    return out


def match(pa, da, pb, db, same, min_shift):
    """返回匹配点对。same=True 表示同一张图内部找，要排除自己和邻近点。"""
    if da is None or db is None or len(pa) < MIN_INLIERS or len(pb) < MIN_INLIERS:
        return None
    knn = cv2.BFMatcher(cv2.NORM_L2).knnMatch(da, db, k=min(8 if same else 2, len(pb)))
    src, dst = [], []
    for ms in knn:
        if same:
            ms = [m for m in ms if np.hypot(*(pa[m.queryIdx] - pb[m.trainIdx])) > min_shift]
        if not ms:
            continue
        best = ms[0]
        rest = [m for m in ms[1:] if np.hypot(*(pb[m.trainIdx] - pb[best.trainIdx])) > 5]
        if (rest and best.distance < 0.8 * rest[0].distance) or (not rest and best.distance < 200):
            src.append(pa[best.queryIdx])
            dst.append(pb[best.trainIdx])
    if len(src) < MIN_INLIERS:
        return None
    return np.array(src, np.float32), np.array(dst, np.float32)


def ncc(ga, gb, M, hull):
    """按变换对齐后，在匹配区域内算归一化相关。对亮度和对比度调整不敏感。"""
    h, w = ga.shape
    warped = cv2.warpAffine(gb, cv2.invertAffineTransform(M), (w, h), flags=cv2.INTER_LINEAR)
    mask = np.zeros((h, w), np.uint8)
    cv2.fillConvexPoly(mask, hull.astype(np.int32), 1)
    inside = cv2.warpAffine(np.ones_like(gb), cv2.invertAffineTransform(M), (w, h))
    sel = (mask > 0) & (inside > 0)
    if sel.sum() < 200:
        return 0.0, 0.0, 1.0
    a = cv2.GaussianBlur(ga, (0, 0), 1.2)[sel].astype(np.float64)
    b = cv2.GaussianBlur(warped, (0, 0), 1.2)[sel].astype(np.float64)
    if a.std() < 3 or b.std() < 3:
        return 0.0, 0.0, 1.0
    return float(np.corrcoef(a, b)[0, 1]), float(sel.sum() / (h * w)), float(b.std() / a.std())


def photo_mask(gray):
    """照片区域为 1。文字、坐标轴和色块周围多是纯白、纯黑或完全没有起伏的像素，组图之间有长直的分隔线，都记为 0。"""
    white, black = (gray >= 245).astype(np.uint8), (gray <= 10).astype(np.uint8)
    still = np.zeros(gray.shape, np.float32)
    still[:-1, :-1] = (gray[:-1, :-1] == gray[:-1, 1:]) & (gray[:-1, :-1] == gray[1:, :-1])
    plain = ((gray >= 250) | (gray <= 3)).astype(np.float32)
    ok = (cv2.boxFilter(plain, -1, (25, 25)) < 0.35) & (cv2.boxFilter(still, -1, (25, 25)) < 0.7)
    lines = np.zeros(gray.shape, np.uint8)
    for m in (white, black & ~cv2.morphologyEx(black, cv2.MORPH_OPEN, np.ones((12, 12), np.uint8))):  # 大片的黑是荧光照片的背景，不算线
        for k in ((1, 45), (45, 1)):
            lines |= cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones(k, np.uint8))
    return (ok & (cv2.dilate(lines, np.ones((19, 19), np.uint8)) == 0)).astype(np.uint8)


def texture(ga, gb, M, hull):
    """去掉大块明暗之后，只在照片区域里再比一次。排版相同而内容不同的组图，这个值接近 0。"""
    h, w = ga.shape
    back = cv2.invertAffineTransform(M)
    sel = np.zeros((h, w), np.uint8)
    cv2.fillConvexPoly(sel, hull.astype(np.int32), 1)
    sel = (sel & photo_mask(ga) & cv2.warpAffine(photo_mask(gb), back, (w, h), flags=cv2.INTER_NEAREST)) > 0
    if sel.sum() < 200:
        return 0.0
    a, b = (cv2.GaussianBlur(x, (0, 0), 1.2) - cv2.GaussianBlur(x, (0, 0), 7) for x in (ga.astype(np.float32), cv2.warpAffine(gb, back, (w, h)).astype(np.float32)))
    a, b = a[sel], b[sel]
    return float(np.corrcoef(a, b)[0, 1]) if a.std() > 0.5 and b.std() > 0.5 else 0.0


def bbox(pts, scale):
    x0, y0 = pts.min(0) / scale
    x1, y1 = pts.max(0) / scale
    return [int(x0), int(y0), int(x1), int(y1)]


def main_cluster(pts, shape):
    """只留聚在一起的那一大片匹配点。远处零星几个点会把比对区域撑大，拉低相似度。"""
    r = max(8, int(0.05 * min(shape)))
    m = np.zeros(shape, np.uint8)
    at = pts.round().astype(int)
    for x, y in at.tolist():
        cv2.circle(m, (x, y), r, 1, -1)
    label = cv2.connectedComponents(m)[1][at[:, 1].clip(0, shape[0] - 1), at[:, 0].clip(0, shape[1] - 1)]
    keep = label == np.bincount(label).argmax()
    return keep if keep.sum() >= MIN_INLIERS else np.ones(len(pts), bool)


def compare(A, B, fa, fb, fb_flip):
    same = A is B
    found = []
    h, w = B["gray"].shape
    shift = 0.06 * min(A["gray"].shape)
    for flipped in (False, True):
        pb, db = fb_flip if flipped else fb
        gb = cv2.flip(B["gray"], 1) if flipped else B["gray"]
        # 图内翻转匹配时，距离要换回原坐标比较
        real_b = flip_pts(pb, w) if flipped and len(pb) else pb
        m = match(fa[0], fa[1], real_b, db, same, shift)
        if m is None:
            continue
        src, dst_real = m
        dst = flip_pts(dst_real, w) if flipped else dst_real
        for _ in range(4):
            if len(src) < MIN_INLIERS:
                break
            M, inl = cv2.estimateAffinePartial2D(src, dst, method=cv2.RANSAC, ransacReprojThreshold=3, maxIters=5000, confidence=0.999)
            if M is None:
                break
            inl = inl.ravel().astype(bool)
            if inl.sum() < MIN_INLIERS:
                break
            s_in, d_in = src[inl], dst_real[inl]
            near = main_cluster(s_in, A["gray"].shape)
            s_in, d_in = s_in[near], d_in[near]
            hull = cv2.convexHull(s_in)
            corr, area, contrast = ncc(A["gray"], gb, M, hull)
            scale = math.hypot(M[0, 0], M[1, 0])
            if corr >= MIN_NCC and area >= 0.002 and 0.2 < scale < 5:
                rec = {"a": A["name"], "b": B["name"], "box_a": bbox(s_in, A["scale"]), "box_b": bbox(d_in, B["scale"]),
                       "transform": {"flipped": flipped, "rotation": round(math.degrees(math.atan2(M[1, 0], M[0, 0]))),
                                     "scale": round(scale * A["scale"] / B["scale"], 2), "contrast": round(contrast, 2)},
                       "matched_points": int(inl.sum()), "similarity": round(corr, 3), "texture": round(texture(A["gray"], gb, M, hull), 3), "area_share_of_a": round(area, 3)}
                # 图内匹配 a→b 和 b→a 会各出现一次
                if not any(same and f["box_a"] != rec["box_a"] and overlap(f["box_a"], rec["box_b"]) > 0.5
                           and overlap(f["box_b"], rec["box_a"]) > 0.5 for f in found):
                    found.append(rec)
            src, dst, dst_real = src[~inl], dst[~inl], dst_real[~inl]
    return found


def looks_like_chart(im, box):
    """照片处处有噪声；统计图和示意图是大片纯色，相邻像素几乎都相同。"""
    x0, y0, x1, y1 = (int(c * im["scale"]) for c in box)
    crop = im["gray"][y0:y1 + 1, x0:x1 + 1]
    if crop.shape[1] < 2 or not crop.size:
        return False
    if (crop == np.bincount(crop.ravel()).argmax()).mean() > 0.6:
        return True
    return float((np.abs(np.diff(crop.astype(int), axis=1)) <= 1).mean()) > 0.85


def overlap(p, q):
    ix = max(0, min(p[2], q[2]) - max(p[0], q[0]))
    iy = max(0, min(p[3], q[3]) - max(p[1], q[1]))
    small = min((p[2] - p[0]) * (p[3] - p[1]), (q[2] - q[0]) * (q[3] - q[1]))
    return ix * iy / small if small else 0.0


def draw(A, B, rec, path):
    panes = []
    for im, box in ((A, rec["box_a"]), (B, rec["box_b"])):
        v = im["bgr"].copy()
        x0, y0, x1, y1 = (int(c * im["scale"]) for c in box)
        cv2.rectangle(v, (x0, y0), (x1, y1), (0, 0, 255), 3)
        s = 700 / v.shape[0]
        panes.append(cv2.resize(v, None, fx=s, fy=s))
    gap = np.full((700, 16, 3), 255, np.uint8)
    write(path, np.hstack([panes[0], gap, panes[1]]))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--out", required=True, help="导出图片和对照图的目录")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    paths, notes, copies = [], [], []
    for f in a.files:
        if f.lower().endswith(".pdf"):
            got = from_pdf(f, out, copies)
            paths += got
            if not got:
                notes.append(f"{f} 没有可导出的位图（可能是矢量图），请把图逐页截图后再传入")
        else:
            paths.append(Path(f))
    imgs = []
    for p in paths:
        im = load(p)
        if im is None:
            notes.append(f"{p} 读不出来，已跳过")
        else:
            imgs.append(im)
    feats = [features(i["gray"]) for i in imgs]
    flips = [features(cv2.flip(i["gray"], 1)) for i in imgs]
    for im, f in zip(imgs, feats):
        if len(f[0]) < 60:
            notes.append(f"{im['name']} 纹理太少（{len(f[0])} 个特征点），程序基本看不出重复，要靠人眼")
    res = []
    for i, j in [(k, k) for k in range(len(imgs))] + list(combinations(range(len(imgs)), 2)):
        for rec in compare(imgs[i], imgs[j], feats[i], feats[j], flips[j]):
            if looks_like_chart(imgs[i], rec["box_a"]):
                rec["likely_chart"] = True
            rec["view"] = str(out / f"match_{len(res) + 1}.png")
            draw(imgs[i], imgs[j], rec, rec["view"])
            res.append(rec)
    print(json.dumps({"images": [i["name"] for i in imgs], "exact_copies": copies, "matches": res, "notes": notes}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
