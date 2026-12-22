---
name: check-paper-images
description: 检查论文图片有没有重复使用、翻转、旋转、拼接或局部涂改，适用于显微照片、Western blot、凝胶、流式图等。用户给出论文 PDF 或图片，问图有没有问题、是不是 P 过、两张图是不是同一张时使用。Find duplicated, flipped, rotated or spliced regions in paper figures (microscopy, blots, gels).
---

# 查图片

程序负责找候选，眼睛负责确认。需要你能看图；当前模型不能看图时，只把对照图交给用户，不下结论。

## 步骤

1. **跑脚本找候选**：
   ```bash
   uv run scripts/find_duplicates.py paper.pdf --out figs/
   # 或直接给图片
   uv run scripts/find_duplicates.py fig2.png fig3.png --out figs/
   ```
   图片原件优于 PDF 里导出的。`transform` 说明 a 要经过什么操作才变成 b：`flipped` 左右翻转、`rotation` 旋转角度、`scale` 缩放、`contrast` 对比度倍数。

2. **逐张看 `match_*.png`**，确认红框里是同一块内容。下面这些会被误报，直接剔除：坐标轴、图例、文字标签、比例尺、示意图里重复的图标、规则的网格或条纹。带 `likely_chart` 的多半属于这一类，最后再看。

3. **自己把每张图再看一遍**。脚本看不出：
   - Western blot 和凝胶里单个条带的重复，因为特征太少；
   - 拼接：背景亮度突变、泳道间有笔直的切线、条带边缘被切齐；
   - 涂抹：一块背景过于干净或过于均匀，噪声与周围不同；
   - 流式散点图里成团的相同点。

   放大到单个条带和单个细胞去看。看着像，就把两块裁出来并排、翻转后再比。

4. **对照图注**。这两处按论文的说法，应该是不同的样本吗？图注或方法里有没有写共用对照、同一视野、拼接？

## 怎么读结果

- 同一张图出现三次，会报成三条匹配（A 和 B、A 和 C、B 和 C）。先归成一组，再逐个对照图注。
- 完全相同，没有变换：可能是共用对照，也可能是贴错。先查图注。
- 有 `flipped`，或 `rotation` 不为 0、`scale` 和 `contrast` 明显偏离 1：贴错文件不会自动产生这些变化，重点核实。先排除整张图被统一翻转的情况，比如采集软件的设置。
- `exact_copies` 是 PDF 里逐像素相同的位图，多数是页眉和 logo，但也要看一眼。
- `similarity` 是对齐后的像素相关性，不是“造假概率”。
- 没有匹配，不等于没有问题。看 `notes` 里哪些图纹理太少。

[Bik 等 2016](https://doi.org/10.1128/mBio.00809-16) 人工查看了 20,621 篇论文，3.8% 有不当的图片重复，其中至少一半带有刻意修改的特征。换句话说，另一半未必是故意的，所以要接着用 `oops-or-fraud` 判断。
