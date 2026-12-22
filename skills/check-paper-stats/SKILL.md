---
name: check-paper-stats
description: 检查论文里报告的数字彼此对不对得上：均值与样本量（GRIM）、均值与标准差（GRIMMER）、百分比与人数、t/F/r/χ²/z 与 p 值、置信区间与 p 值。用户给出论文表格或统计结果、怀疑数字有问题、想重算 p 值时使用。Check reported statistics for internal consistency (GRIM, GRIMMER, p-value recomputation, CI vs p).
---

# 查数字

只用论文写出来的数字，看它们能不能同时成立。脚本 [scripts/check_stats.py](scripts/check_stats.py) 只需要 Python，不用装别的。

## 步骤

1. **抓正文里的检验结果**，自动重算 p：
   ```bash
   python3 scripts/check_stats.py text paper.txt
   ```
   PDF 先用 `pdftotext -layout` 转成文字。脚本只认 `t(28) = 2.20, p = .036` 这类标准写法，抓到的条数要和论文里实际的条数比一比，漏掉的走第 2 步。

2. **把表格整理成 JSON，批量检查**：
   ```json
   [
     {"check": "grimmer", "loc": "表1 对照组", "mean": "7.11", "sd": "1.75", "n": 28, "scale": [0, 10]},
     {"check": "percent", "loc": "表1 女性", "pct": "43.5", "count": 12, "n": 28},
     {"check": "ttest", "loc": "表2 IL-6", "m1": "42.1", "sd1": "2.4", "n1": 12, "m2": "35.3", "sd2": "2.1", "n2": 12, "p": "=0.044", "t": "2.13"},
     {"check": "ci", "loc": "表3 主要结局", "est": "1.52", "lo": "1.10", "hi": "2.10", "p": "=0.011", "kind": "ratio"}
   ]
   ```
   ```bash
   python3 scripts/check_stats.py batch items.json
   ```
   数字按原文抄成字符串，`"3.50"` 不能写成 `3.5`。HR、OR、RR 的 `kind` 用 `ratio`，差值用 `diff`。`ttest` 的 `t` 可省；论文报告了 t 值就填上，能帮着找出是哪个数写错。

3. **每条 `inconsistent` 都回原文核对一遍**，再看输出里的 `assumes`（前提成立吗）和 `slips`（哪种手滑能解释）。

## 选哪个检查

| 手上有 | 用 | 前提 |
| --- | --- | --- |
| 均值、n | `grim` | 原始数据是整数，n 较小 |
| 均值、SD、n | `grimmer` | 同上；知道量表范围就加 `scale` |
| 百分比、n | `percent` | — |
| 两组均值、SD、n、p | `ttest` | 独立样本、没有校正 |
| 点估计、95% 区间、p | `ci` | 正态近似 |

量表是多题平均时，GRIM 和 GRIMMER 要加 `items`（题数）。连续测量值（血压、浓度、时间）不能用 GRIM。

## 怎么读结果

- 对不上，说明**至少有一个数写错了，或者前提没弄对**，仅此而已。这类错误很常见：一项对 25 万多个 p 值的统计发现，约一半的心理学论文至少有一处 p 值对不上。
- `decision_flip: true` 表示错误改变了显著性，优先处理。
- `slips` 里的 `chance` 是随便一个数字也能碰巧符合的概率。0.76 的“缺失值解释”几乎等于没解释，需要别的证据。`chance` 小的那个不一定就是对的，几种手滑都能解释时，看哪一种还得到摘要、t 值等其他数字的支持。没给 `chance` 的，看它能不能同时让几个数都对上。
- 对得上，不代表数据是真的。编出来的数据也可以算得一致。

方法出处和已知的误报来源见 [references/methods.md](references/methods.md)。要判断是手滑还是造假，用 `oops-or-fraud`。
