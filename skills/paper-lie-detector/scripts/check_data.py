#!/usr/bin/env python3
"""在原始数据表里找“独立测量不该有的关系”。

用法：
  python3 check_data.py 表.csv [更多文件 ...] [--top 40]
  uv run --with openpyxl --with xlrd check_data.py 数据.xlsx 旧数据.xls

一张工作表里拼了很多小表也可以：脚本按列切成一段段连续的数字，标题取上方的文字。
多个文件一起传入，会跨工作表、跨文件比较。

会找：两段数字之间固定差值或固定倍数、小数部分相同、整段重复、重复行、等差数列、
末位数字分布异常、取整习惯不一致、排序被打乱的行、重复编号、同一列混用字体。

输出 JSON。
  where            列名加单元格范围，行号与表格软件一致
  exception_rows   不符合规律的行（同样是表格软件里的行号）
  expected_by_chance  按这次比较的总次数，纯属巧合预计会出现几处；越接近 0 越难说是巧合
  innocent         无辜解释，逐条排除之后才能往下说
"""
import argparse
import csv
import json
import math
import re
import sys
from bisect import bisect_right
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

RUN = 5            # 从连续多少个相同数值开始算“整段重复”
MIN_ROWS = 8       # 比较两段数字所需的最少行数
MAX_CHANCE = 1e-3  # 预计巧合次数低于它才报告
MAX_DEC = 10
NUM = re.compile(r"[-+]?\d*\.?\d+")
MISSING = {"", "na", "n/a", "nan", "null", "none", "-", "—", ".", "缺失"}

INNOCENT = {
    "constant_difference": ["一列是由另一列算出来的（扣背景、换零点）", "仪器校准偏移", "列名其实指同一批样本"],
    "constant_ratio": ["单位换算", "归一化或稀释倍数", "一列是由另一列算出来的"],
    "same_decimals": ["一列是另一列加减整数得到的派生量", "仪器分辨率粗，小数只有少数几种取值"],
    "repeated_run": ["几个组共用同一批对照，且论文写明了", "复制粘贴时选错了列", "同一数据在不同图里重复展示"],
    "duplicate_rows": ["导出或合并表格时重复了记录", "同一样本的技术重复被并排记录"],
    "arithmetic_run": ["时间、剂量、编号等本来就等间隔的列", "插值或拟合曲线的输出"],
    "last_digit": ["仪器读数只能取 0/5 或偶数", "人手填写时习惯取整", "单位换算或四舍五入后的数据", "数值范围太窄"],
    "round_numbers": ["一列是人手填的，另一列由系统或仪器记录", "两次采集的填写要求不同"],
    "sort_break": ["分批录入，后补的记录插在了中间", "按别的列排过序", "编号本来就不要求连续"],
    "uniform_random": ["论文写明是模拟、随机分配或等距设计的变量", "坐标、角度、相位、时刻、百分位这类本来就均匀的量", "按配额在各区间抽取了同样多的样本", "入选标准把取值范围卡得很窄"],
    "duplicate_id": ["同一对象有多条记录", "编号录入错误"],
    "mixed_font": ["数据来自几个人或几个文件，合并时保留了原格式", "为了标注而手动改过字体"],
}


# ---------- 读文件 ----------

def cell_text(c):
    if c is None or isinstance(c, bool):
        return ""
    if isinstance(c, float):  # 去掉 0.30000000000000004 这类浮点噪声
        return f"{c:.{MAX_DEC}f}".rstrip("0").rstrip(".") if abs(c) < 1e15 else str(c)
    return str(c).strip()


def read_tables(path):
    """产出 (表名, 行列表, 字体表或 None)。"""
    path = Path(path)
    kind = path.suffix.lower()
    if kind in (".xlsx", ".xlsm"):
        try:
            import openpyxl
        except ImportError:
            sys.exit("读取 xlsx 需要 openpyxl：uv run --with openpyxl check_data.py 文件.xlsx，或先另存为 CSV")
        small = path.stat().st_size < 3_000_000  # 大文件不读格式，太慢
        wb = openpyxl.load_workbook(path, data_only=True, read_only=not small)
        for ws in wb:
            if not hasattr(ws, "iter_rows"):
                continue
            rows, fonts = [], []
            for r in ws.iter_rows():
                rows.append([cell_text(c.value) for c in r])
                if small:
                    fonts.append([c.font.name if c.value is not None else None for c in r])
            yield f"{path.name}[{ws.title}]", rows, fonts or None
    elif kind == ".xls":
        try:
            import xlrd
        except ImportError:
            sys.exit("读取 xls 需要 xlrd：uv run --with xlrd check_data.py 文件.xls，或先另存为 CSV")
        wb = xlrd.open_workbook(path, formatting_info=True)
        for ws in wb.sheets():
            rows = [[cell_text(ws.cell_value(i, j)) for j in range(ws.ncols)] for i in range(ws.nrows)]
            fonts = [[wb.font_list[wb.xf_list[ws.cell_xf_index(i, j)].font_index].name for j in range(ws.ncols)] for i in range(ws.nrows)]
            yield f"{path.name}[{ws.name}]", rows, fonts
    else:
        raw = path.read_bytes()
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("gb18030")
        rows = csv.reader(text.splitlines(), delimiter="\t" if kind == ".tsv" else ",")
        yield path.name, [[c.strip() for c in r] for r in rows], None


def letter(j):
    s = ""
    j += 1
    while j:
        j, r = divmod(j - 1, 26)
        s = chr(65 + r) + s
    return s


def dec(s):
    return len(s.split(".")[1]) if "." in s else 0


class Block:
    """一列里连续的一段数字。v 是放大 10^MAX_DEC 倍后的整数，避免浮点误差。"""

    def __init__(self, table, col, rows, raw, label, many):
        self.table, self.col, self.rows, self.raw, self.label = table, col, rows, raw, label
        self.dec = min(MAX_DEC, max(map(dec, raw)))
        self.v = [self.scale(s) for s in raw]
        self.at = dict(zip(rows, self.v))
        self.distinct = len(set(self.v))
        self.rich = self.distinct >= max(4, 0.3 * len(self.v))  # 取值太少的列撞上不稀奇
        self.where = (f"{table} " if many else "") + f"{label} [{letter(col)}{rows[0]}:{letter(col)}{rows[-1]}]"

    @staticmethod
    def scale(s):
        neg, s = s.startswith("-"), s.lstrip("+-")
        a, _, b = s.partition(".")
        n = int(a or 0) * 10 ** MAX_DEC + int((b + "0" * MAX_DEC)[:MAX_DEC])
        return -n if neg else n


def header(rows, top, j):
    """往上找最多 3 行文字作标题；合并单元格只有最左边有字，所以空格往左找。"""
    out = []
    for i in range(top - 1, max(-1, top - 4), -1):
        row = rows[i]
        k = j
        if out:
            while k > 0 and (k >= len(row) or not row[k]):
                k -= 1
        t = row[k] if k < len(row) else ""
        if not t:
            continue
        if NUM.fullmatch(t):
            break
        if t not in out:
            out.append(t)
    return " / ".join(reversed(out))[:80] or f"第{j + 1}列"


def blocks(name, rows, many=False):
    out = []
    for j in range(max(map(len, rows), default=0)):
        run, gap = [], 0

        def flush():
            if len(run) >= RUN:
                out.append(Block(name, j, [i + 1 for i, _ in run], [s for _, s in run], header(rows, run[0][0], j), many))
            run.clear()
        for i, r in enumerate(rows):
            s = r[j] if j < len(r) else ""
            if NUM.fullmatch(s):
                run.append((i, s))
                gap = 0
            elif s.lower() in MISSING:
                gap += 1
                if gap >= 2:
                    flush()
            else:
                flush()
        flush()
    return out


# ---------- 概率 ----------

def log10_tail(k, n, p):
    """n 次里至少 k 次的概率上界（Chernoff），取 log10。"""
    q = k / n
    if q <= p:
        return 0.0
    p = max(p, 1e-12)
    kl = q * math.log(q / p) + (0 if q == 1 else (1 - q) * math.log((1 - q) / (1 - p)))
    return -n * kl / math.log(10)


def found(kind, where, detail, chance=None, **kw):
    out = {"type": kind, "where": where, "detail": detail, **kw}
    if chance is not None:
        out["expected_by_chance"] = float(f"{10 ** max(chance, -300):.1g}")
        out["_rank"] = chance
    out["innocent"] = INNOCENT[kind]
    return out


# ---------- 两段数字之间的关系 ----------

def aligned(a, b):
    if a.table == b.table:
        rows = [r for r in a.rows if r in b.at]
        if len(rows) >= MIN_ROWS:
            return [a.at[r] for r in rows], [b.at[r] for r in rows], rows
    if len(a.v) == len(b.v) >= MIN_ROWS:
        return a.v, b.v, b.rows
    return None


def sample(x, y):
    """前 8 对数，原样写出来。"""
    show = lambda v: f"{v / 10 ** MAX_DEC:.{MAX_DEC}f}".rstrip("0").rstrip(".")
    return [[show(p), show(q)] for p, q in zip(x[:8], y[:8])]


def relations(bs, derived):
    use = [b for b in bs if b.rich and len(b.v) >= MIN_ROWS]
    log_pairs = math.log10(max(1, len(use) * (len(use) - 1) / 2))
    unit = 10 ** MAX_DEC
    for a, b in combinations(use, 2):
        got = aligned(a, b)
        if not got:
            continue
        x, y, rows = got
        n, where = len(x), f"{a.where} 与 {b.where}"
        diff, k = Counter(q - p for p, q in zip(x, y)).most_common(1)[0]
        if k >= max(5, 0.5 * n):
            if diff == 0:  # 相同的数由 repeated_run 报告
                if k >= 0.8 * n:
                    derived.add(b)
                    continue
            else:
                fb = Counter(y)
                # 错开配对时出现同一差值的比例；k 对本来就对齐的不算
                base = max((sum(fb[p + diff] for p in x) - k) / (n * (n - 1)), unit / 10 ** b.dec / max(1, max(y) - min(y)))
                # 两列都排过序时，相邻行的差也会接近，用错开 1–3 行的配对估计背景
                lag = [y[i + s] - x[i] == diff for s in (-3, -2, -1, 1, 2, 3) for i in range(max(0, -s), min(n, n - s))]
                chance = log_pairs + log10_tail(k, n, max(base, sum(lag) / len(lag)))
                if chance < math.log10(MAX_CHANCE):
                    if k >= 0.8 * n:
                        derived.add(b)
                    yield found("constant_difference", where, f"{k}/{n} 行的差都是 {diff / unit:g}", chance, pairs=sample(x, y),
                                exception_rows=[r for r, p, q in zip(rows, x, y) if q - p != diff][:30])
                    continue
        pairs = [(p, q, r) for p, q, r in zip(x, y, rows) if p and q]
        if len(pairs) >= MIN_ROWS:
            ratio = sorted(q / p for p, q, _ in pairs)[len(pairs) // 2]
            tol = unit / 2 / 10 ** b.dec + abs(ratio) * unit / 2 / 10 ** a.dec
            fit = {r for p, q, r in pairs if abs(q - ratio * p) <= tol * 1.0001}
            ys = sorted(q for _, q, _ in pairs)
            spread = ys[len(ys) * 9 // 10] - ys[len(ys) // 10]
            if len(fit) >= 0.8 * len(pairs) and spread > 40 * tol and ratio != 1:
                derived.add(b)
                chance = log_pairs + log10_tail(len(fit), len(pairs), min(1, 4 * tol / spread))
                yield found("constant_ratio", where, f"{len(fit)}/{len(pairs)} 行的比值都约为 {ratio:.5g}", chance, pairs=sample(x, y),
                            exception_rows=[r for *_, r in pairs if r not in fit][:30])
                continue
        if min(a.dec, b.dec) >= 1:
            same = [r for p, q, r in zip(x, y, rows) if p != q and (p - q) % unit == 0]
            if len(same) >= max(5, 0.3 * n):
                fa, fb = Counter(p % unit for p in x), Counter(q % unit for q in y)
                base = max((sum(c * fb[f] for f, c in fa.items()) - len(same)) / (n * (n - 1)), 10.0 ** -min(a.dec, b.dec, 4))
                kinds = len({a.at.get(r, b.at.get(r, 0)) % unit for r in same})
                chance = log_pairs + log10_tail(len(same), n, base)
                if chance < math.log10(MAX_CHANCE) and kinds >= 4 and base < 0.3:
                    yield found("same_decimals", where, f"{len(same)}/{n} 行小数部分相同、整数部分不同（随机情况约 {n * base:.1f} 行）",
                                chance, pairs=sample(x, y), rows=same[:30])


def repeated_runs(bs):
    index = defaultdict(list)
    for c, b in enumerate(bs):
        for k in range(len(b.v) - RUN + 1):
            gram = tuple(b.v[k:k + RUN])
            if len(set(gram)) >= 4 and len({q - p for p, q in zip(gram, gram[1:])}) > 1:
                index[gram].append((c, k))
    diag = defaultdict(set)
    for hits in index.values():
        for (c1, k1), (c2, k2) in combinations(hits[:50], 2):
            if c1 != c2 or abs(k1 - k2) >= RUN:
                diag[c1, c2, k2 - k1].add(k1)
    log_pairs = math.log10(max(1, len(bs) ** 2 / 2))
    freq, merged = {}, defaultdict(list)
    for (c1, c2, off), starts in sorted(diag.items()):
        A, B = bs[c1], bs[c2]
        f = freq.setdefault(c2, Counter(B.v))
        starts = sorted(starts)
        while starts:
            a = b = starts.pop(0)
            while starts and starts[0] == b + 1:
                b = starts.pop(0)
            e = b + RUN - 1
            chance = log_pairs + math.log10(len(A.v) * len(B.v)) + sum(math.log10(f[v] / len(B.v)) for v in A.v[a:e + 1])
            if chance < math.log10(MAX_CHANCE):
                merged[c1, c2].append((chance, a, e, off))
    for (c1, c2), runs in merged.items():
        A, B = bs[c1], bs[c2]
        chance, a, e, off = min(runs)
        more = f"；另有 {len(runs) - 1} 段较短的重复" if len(runs) > 1 else ""
        yield found("repeated_run", f"{A.where} 与 {B.where}",
                    f"前者第{A.rows[a]}–{A.rows[e]}行与后者第{B.rows[a + off]}–{B.rows[e + off]}行，连续 {e - a + 1} 个数值完全相同{more}",
                    chance, values=A.raw[a:e + 1][:10])


def duplicate_rows(bs, derived):
    """同一张表里整行相同。由别的列换算来的列不算独立证据。"""
    groups = defaultdict(list)
    for b in bs:
        if b.rich and b not in derived:
            groups[b.table, b.rows[0]].append(b)
    for use in groups.values():
        # 都排过序的列，相邻行撞上很正常，只留一列
        ordered = [b for b in use if all(p <= q for p, q in zip(b.v, b.v[1:]))]
        use = [b for b in use if b not in ordered[1:]]
        if len(use) < 2:
            continue
        seen = defaultdict(list)
        rows = sorted(set().union(*[b.at for b in use]))
        for r in rows:
            key = tuple(b.at.get(r) for b in use)
            if sum(v is not None for v in key) >= 2:
                seen[key].append(r)
        dup = [v for v in seen.values() if len(v) > 1]
        n = len(rows)
        chance = math.log10(n * (n - 1) / 2)
        for b in use:
            m = len(b.v)
            chance += math.log10((sum(k * (k - 1) for k in Counter(b.v).values()) + 1) / (m * (m - 1)))
        if dup and chance < math.log10(0.05):
            yield found("duplicate_rows", "、".join(b.where for b in use[:6]), f"{len(dup)} 组行的数值完全相同", chance, rows=dup[:20])


# ---------- 单独一段数字 ----------

def arithmetic_runs(bs):
    for b in bs:
        v = b.v
        if len(v) < MIN_ROWS or len({q - p for p, q in zip(v, v[1:])}) <= 2 or is_index(b):
            continue  # 整列（几乎）等差通常是编号或时间
        i = 0
        while i < len(v) - 1:
            j, step = i + 1, v[i + 1] - v[i]
            while j + 1 < len(v) and v[j + 1] - v[j] == step:
                j += 1
            if step and j - i + 1 >= 6:
                yield found("arithmetic_run", f"{b.where} 第{b.rows[i]}–{b.rows[j]}行",
                            f"连续 {j - i + 1} 个数是公差 {step / 10 ** MAX_DEC:g} 的等差数列")
            i = j


def is_index(b):
    """编号列：整数、几乎不重复、大体递增。"""
    up = sum(q > p for p, q in zip(b.v, b.v[1:]))
    return b.dec == 0 and b.distinct >= 0.95 * len(b.v) and up >= 0.9 * (len(b.v) - 1)


def chi2_sf9(x):
    """自由度 9 的卡方上尾概率（奇数自由度有闭式）。"""
    s, term = 0.0, math.sqrt(x / 2) / math.gamma(1.5)
    for k in range(4):
        s += term
        term *= (x / 2) / (k + 1.5)
    return math.erfc(math.sqrt(x / 2)) + math.exp(-x / 2) * s


def last_digit(bs):
    for b in bs:
        # 表格软件会吃掉末尾的 0，按该列最多小数位补齐
        digits = [str(abs(v) // 10 ** (MAX_DEC - b.dec))[-1] for v in b.v if abs(v) // 10 ** (MAX_DEC - b.dec) >= 100]
        if len(digits) < 100 or not b.rich and b.distinct < 50 or is_index(b) or b.dec > 6:
            continue
        cnt, e = Counter(digits), len(digits) / 10
        chi = sum((cnt.get(str(k), 0) - e) ** 2 / e for k in range(10))
        chance = math.log10(max(chi2_sf9(chi), 1e-300) * len(bs))
        if chance < math.log10(MAX_CHANCE):
            yield found("last_digit", b.where, f"末位数字分布不均匀，n={len(digits)}，χ²(9)={chi:.1f}", chance,
                        counts={str(k): cnt.get(str(k), 0) for k in range(10)})


def round_numbers(bs):
    """人手填写的大数会有很多整百整千，随机数生成器不会。同一张表里两种都有，值得一看。"""
    unit = 10 ** MAX_DEC
    groups = defaultdict(list)
    for b in bs:
        big = [v for v in b.v if abs(v) >= 1000 * unit]
        if b.dec == 0 and len(big) >= 200 and not is_index(b):
            groups[b.table].append((b, sum(v % (100 * unit) == 0 for v in big), len(big)))
    for cols in groups.values():
        some = [(b, k, n) for b, k, n in cols if k / n > 0.03]
        none = [(b, k, n) for b, k, n in cols if k / n < 0.015]
        if some and none:
            def show(xs):
                return "；".join(f"{b.where} {k / n:.1%}（{k}/{n}）" for b, k, n in xs[:8])
            yield found("round_numbers", none[0][0].table, "整百数的比例（随机约 1%）：" + show(some) + "。而 " + show(none))


def misplaced(v):
    """最长不降子序列之外的下标：至少要挪动这些行，才能恢复排序。"""
    tails, at, prev = [], [], [-1] * len(v)
    for i, x in enumerate(v):
        k = bisect_right(tails, x)
        if k == len(tails):
            tails.append(x)
            at.append(i)
        else:
            tails[k], at[k] = x, i
        prev[i] = at[k - 1] if k else -1
    keep, i = set(), at[-1]
    while i >= 0:
        keep.add(i)
        i = prev[i]
    return [i for i in range(len(v)) if i not in keep]


def ks_uniform(v):
    """和均匀分布比。最小值和最大值只用来定范围，不参与检验。返回（D, p）。"""
    v = sorted(v)
    lo, span, v = v[0], v[-1] - v[0], v[1:-1]
    n = len(v)
    d = max(max((i + 1) / n - (x - lo) / span, (x - lo) / span - i / n) for i, x in enumerate(v))
    t = (math.sqrt(n) + 0.12 + 0.11 / math.sqrt(n)) * d
    return d, min(1.0, max(0.0, 2 * sum((-1) ** (k - 1) * math.exp(-2 * k * k * t * t) for k in range(1, 101)))) if t > 0.2 else 1.0


def uniform_random(bs):
    """一列数，或同一张表里相邻两列的差，和均匀分布的随机数没有区别。真实的量很少这样。"""
    unit = 10 ** MAX_DEC

    def looks(v):
        if len(v) < 200 or len(set(v)) < 0.6 * len(v) or sum(q > p for p, q in zip(v, v[1:])) > 0.9 * len(v) or sum(q < p for p, q in zip(v, v[1:])) > 0.9 * len(v):
            return None
        d, p = ks_uniform(v)
        lo, hi = min(v), max(v)
        bins = Counter(min(19, 20 * (x - lo) // (hi - lo)) for x in v)
        return (len(v), lo / unit, hi / unit, d, p, [bins[k] for k in range(20)]) if p > 0.05 else None

    def say(where, got):
        n, lo, hi, d, p, bins = got
        return found("uniform_random", where, f"n={n}，在 {lo:g} 到 {hi:g} 之间，和均匀分布的随机数没有区别（KS 检验 D={d:.3f}，p={p:.2f}）：没有集中的区间，到两端突然截断", n=n, range=[lo, hi], bins=bins, _rank=-1000.0)
    flat = set()
    for b in bs:
        if not is_index(b) and (got := looks(b.v)):
            flat.add(id(b))
            yield say(b.where, got)
    tables = defaultdict(list)
    for b in bs:
        if len(b.v) >= 200 and id(b) not in flat and not is_index(b):
            tables[b.table].append(b)
    for group in tables.values():
        for i, a in enumerate(group):
            for b in group[i + 1:i + 3]:
                rows = [r for r in a.rows if r in b.at]
                if len(rows) >= 200 and (got := looks([b.at[r] - a.at[r] for r in rows])):
                    yield say(f"{b.where} 减去 {a.where}", got)


def sort_breaks(bs):
    """整张表按某列排好了序，却有零星几行错位。也看先按分组列、再按这一列排序的情况。"""
    for b in bs:
        n = len(b.v)
        if n < 30 or b.distinct < 8:
            continue
        options = [(None, [range(n)])]
        for g in bs:
            if g.table == b.table and g is not b and g.rows == b.rows and 2 <= g.distinct <= 8:
                cuts = [0] + [i for i in range(1, n) if g.v[i] != g.v[i - 1]] + [n]
                if len(cuts) == g.distinct + 1:
                    options.append((g, [range(p, q) for p, q in zip(cuts, cuts[1:])]))
        found_here = [([r[i] for r in runs for i in misplaced([b.v[k] for k in r])], g) for g, runs in options]
        moved, g = min(found_here, key=lambda t: len(t[0]))
        if not moved or len(moved) > 0.1 * n:
            continue
        yield found("sort_break", b.where, (f"按 {g.label} 分组后，" if g else "") + f"{n} 行里有 {n - len(moved)} 行按大小排好了序，至少 {len(moved)} 行不在应有的位置",
                    rows=[b.rows[i] for i in moved][:30])
        dup = [v for v, k in Counter(b.v).items() if k > 1]
        if b.dec == 0 and b.distinct >= 0.95 * n and dup:
            yield found("duplicate_id", b.where, f"{len(dup)} 个编号出现了不止一次",
                        rows={str(v // 10 ** MAX_DEC): [r for r, x in zip(b.rows, b.v) if x == v] for v in dup[:20]})


def mixed_fonts(bs, fonts):
    for b in bs:
        f = fonts.get(b.table)
        if not f or len(b.v) < 20:
            continue
        cnt = Counter(f[r - 1][b.col] for r in b.rows)
        if len(cnt) > 1 and cnt.most_common(2)[1][1] >= max(3, 0.02 * len(b.v)):
            yield found("mixed_font", b.where, "同一列用了不同字体：" + "，".join(f"{k} {v} 格" for k, v in cnt.most_common(4)))


def summary(b):
    x = [v / 10 ** MAX_DEC for v in b.v]
    m = sum(x) / len(x)
    sd = math.sqrt(sum((t - m) ** 2 for t in x) / (len(x) - 1))
    return {"where": b.where, "n": len(x), "mean": float(f"{m:.5g}"), "sd": float(f"{sd:.4g}")}


def scan(tables):
    """tables: [(表名, 行列表, 字体表或 None)]"""
    bs, fonts = [], {}
    for name, rows, f in tables:
        bs += blocks(name, rows, many=len(tables) > 1)
        fonts[name] = f
    derived = set()
    out = list(relations(bs, derived))
    out += duplicate_rows(bs, derived)
    out += mixed_fonts(bs, fonts)
    for fn in (uniform_random, repeated_runs, arithmetic_runs, last_digit, round_numbers, sort_breaks):
        out += fn(bs)
    out.sort(key=lambda f: f.pop("_rank", -3.0))
    return bs, out


def pick(out, top):
    """每类先各取一些，免得某一类刷屏，把别的线索挤掉。"""
    seen, first, rest = Counter(), [], []
    for f in out:
        seen[f["type"]] += 1
        (first if seen[f["type"]] <= max(3, top // 5) else rest).append(f)
    keep = {id(f) for f in (first + rest)[:top]}
    return [f for f in out if id(f) in keep]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--top", type=int, default=40, help="最多列出多少条，最难用巧合解释的在前（默认 40）")
    ap.add_argument("--columns", action="store_true", help="同时列出每一段数字的 n、均值、SD，用来和论文核对")
    a = ap.parse_args(argv)
    bs, out = scan([t for f in a.files for t in read_tables(f)])
    report = {"number_blocks": len(bs), "findings_total": len(out), "by_type": dict(Counter(f["type"] for f in out)), "findings": pick(out, a.top)}
    if a.columns:
        report["columns"] = [summary(b) for b in bs]
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
