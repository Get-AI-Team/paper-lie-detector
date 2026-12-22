# 运行：uv run --with numpy --with opencv-python-headless --with pypdfium2 python -m unittest tests.test_images
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import cv2
    import numpy as np
except ImportError:
    raise unittest.SkipTest("需要 numpy 和 opencv-python-headless")

ROOT = Path(__file__).parents[1]
SCRIPT = ROOT / "skills/paper-lie-detector/scripts/find_duplicates.py"


def cells(seed, size=360, n=60):
    rng = np.random.default_rng(seed)
    img = rng.normal(30, 5, (size, size)).astype(np.float32)
    for _ in range(n):
        c = tuple(int(v) for v in rng.integers(0, size, 2))
        cv2.ellipse(img, c, tuple(int(v) for v in rng.integers(6, 18, 2)), float(rng.uniform(0, 180)), 0, 360, float(rng.uniform(70, 220)), -1)
        cv2.circle(img, (c[0] + int(rng.integers(-5, 6)), c[1] + 2), 2, float(rng.uniform(150, 250)), -1)
    img = cv2.GaussianBlur(img, (0, 0), 1.2) + rng.normal(0, 3, img.shape)
    return np.clip(img, 0, 255).astype(np.uint8)


def run(*files):
    with tempfile.TemporaryDirectory() as t:
        paths = []
        for i, f in enumerate(files):
            if isinstance(f, np.ndarray):
                p = Path(t) / f"im{i}.png"
                cv2.imwrite(str(p), f)
                f = p
            paths.append(str(f))
        out = subprocess.run([sys.executable, str(SCRIPT), *paths, "--out", t + "/out"], capture_output=True, text=True, check=True)
        return json.loads(out.stdout)


class Images(unittest.TestCase):
    def test_different_images_do_not_match(self):
        self.assertEqual(run(*[cells(s) for s in range(1, 6)])["matches"], [])

    def test_rotated_rescaled_recontrasted_copy(self):
        a = cells(11)
        b = cv2.warpAffine(a, cv2.getRotationMatrix2D((180, 180), 25, 0.85), (360, 360), borderValue=30)
        b = np.clip(b.astype(np.float32) * 0.7 + 40, 0, 255).astype(np.uint8)
        m = run(a, b)["matches"]
        self.assertEqual(len(m), 1)
        self.assertFalse(m[0]["transform"]["flipped"])
        self.assertAlmostEqual(abs(m[0]["transform"]["rotation"]), 25, delta=2)
        self.assertAlmostEqual(m[0]["transform"]["scale"], 0.85, delta=0.05)
        self.assertAlmostEqual(m[0]["transform"]["contrast"], 0.7, delta=0.07)

    def test_partial_overlap(self):
        big = cells(12, 520, 120)
        m = run(big[:360, :360], big[150:510, 150:510])["matches"]
        self.assertEqual(len(m), 1)

    def test_copy_move_inside_one_image(self):
        a = cells(13, 520, 120)
        a[330:500, 330:500] = a[20:190, 20:190]
        m = run(a)["matches"]
        self.assertEqual(len(m), 1)

    def test_axes_are_marked_as_chart(self):
        def bars(heights):
            im = np.full((400, 600), 255, np.uint8)
            cv2.line(im, (60, 20), (60, 340), 0, 2)
            cv2.line(im, (60, 340), (580, 340), 0, 2)
            for i, (name, h) in enumerate(zip(["Control", "XQ-17", "Vehicle"], heights)):
                cv2.rectangle(im, (110 + i * 160, 340 - h), (200 + i * 160, 339), 120, -1)
                cv2.putText(im, name, (100 + i * 160, 375), cv2.FONT_HERSHEY_SIMPLEX, 0.8, 0, 2, cv2.LINE_AA)
            cv2.putText(im, "Score (0-10) by group", (120, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, 0, 2, cv2.LINE_AA)
            return im
        m = run(bars([200, 120, 210]), bars([90, 250, 160]))["matches"]
        self.assertTrue(m)
        self.assertTrue(all(x.get("likely_chart") for x in m))

    def test_demo(self):
        r = run(ROOT / "examples/demo/fig2.png", ROOT / "examples/demo/fig3.png")
        self.assertFalse(any("likely_chart" in m for m in r["matches"]))
        self.assertEqual(sorted((m["a"], m["b"], m["transform"]["flipped"]) for m in r["matches"]),
                         [("fig2.png", "fig2.png", True), ("fig2.png", "fig3.png", False), ("fig2.png", "fig3.png", True)])


if __name__ == "__main__":
    unittest.main()
