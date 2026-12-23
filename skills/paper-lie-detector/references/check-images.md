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

2. **逐张看 `match_*.png`**，确认红框里是同一块内容。下面这些会被误报，直接剔除：坐标轴、图例、文字标签、比例尺、示意图里重复的图标、规则的网格或条纹。带 `likely_chart` 的多半属于这一类，最后再看。`texture` 是照片纹理的相关性：接近 1 才像同一张照片，接近 0 多半只是排版相似。

3. **自己把每张图再看一遍**。脚本看不出：
   - Western blot 和凝胶里单个条带的重复，因为特征太少；
   - 拼接：背景亮度突变、泳道间有笔直的切线、条带边缘被切齐；
   - 涂抹：一块背景过于干净或过于均匀，噪声与周围不同；
   - 流式散点图里成团的相同点。

   放大到单个条带和单个细胞去看。看着像，就把两块裁出来并排、翻转后再比。坐标是左、上、右、下，不要翻转就去掉 `ImageOps.mirror`：
   ```bash
   uv run --with pillow python -c "
   from PIL import Image, ImageOps
   im = Image.open('fig2.png').convert('L')
   a, b = im.crop((26, 44, 446, 464)), im.crop((472, 516, 892, 936))
   b = ImageOps.mirror(b)
   out = Image.new('L', (a.width + b.width + 10, max(a.height, b.height)), 255)
   out.paste(ImageOps.autocontrast(a), (0, 0)); out.paste(ImageOps.autocontrast(b), (a.width + 10, 0))
   out.resize((out.width * 2, out.height * 2)).save('compare.png')"
   ```

4. **对照图注**。这两处按论文的说法，应该是不同的样本吗？图注或方法里有没有写共用对照、同一视野、拼接？

## 怎么读结果

- 同一张图出现三次，会报成三条匹配（A 和 B、A 和 C、B 和 C）。先归成一组，再逐个对照图注。
- 完全相同，没有变换：可能是共用对照，也可能是贴错。先查图注。
- 有 `flipped`，或 `rotation` 不为 0、`scale` 和 `contrast` 明显偏离 1：贴错文件不会自动产生这些变化，重点核实。先排除整张图被统一翻转的情况，比如采集软件的设置。
- `exact_copies` 是 PDF 里逐像素相同的位图，多数是页眉和 logo，但也要看一眼。
- `similarity` 是对齐后的像素相关性，不是“造假概率”。
- 没有匹配，不等于没有问题。看 `notes` 里哪些图纹理太少。

[Bik 等 2016](https://doi.org/10.1128/mBio.00809-16) 人工查看了 20,621 篇论文，3.8% 有不当的图片重复，其中至少一半带有刻意修改的特征。换句话说，另一半未必是故意的，所以要接着按 [verdict.md](verdict.md) 判断。
