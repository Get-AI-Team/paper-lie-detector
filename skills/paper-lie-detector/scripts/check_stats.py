#!/usr/bin/env python3
"""用论文里已经报告的数字，检查这些数字彼此是否对得上。只依赖 Python 标准库。

单条：
  check_stats.py grim    --mean 3.47 --n 28 [--items 1]
  check_stats.py grimmer --mean 3.47 --sd 1.12 --n 28 [--items 1] [--scale 1 7]
  check_stats.py percent --pct 43.5 --n 28 [--count 12]
  check_stats.py ttest   --m1 5.1 --sd1 1.2 --n1 20 --m2 4.0 --sd2 1.1 --n2 20 --p "<0.01" [--t 3.02]
  check_stats.py ci      --est 1.52 --lo 1.10 --hi 2.10 --p "=0.011" --kind ratio
  check_stats.py text    paper.txt          # 从正文里抓 t/F/r/χ²/z 和 p，重算 p

批量（推荐，先把表格整理成 JSON）：
  check_stats.py batch items.json
  items.json: [{"check": "grim", "loc": "表1 对照组", "mean": "3.47", "n": 28}, ...]

均值、标准差、百分比请按论文原样传字符串（"3.50" 不要写成 3.5），小数位数是判断依据。

输出 JSON。status 只有三种：
  consistent    对得上（不等于数据是真的）
  inconsistent  对不上（不等于伪造，见 honest_errors）
  not_testable  这个检查在这里没有分辨力
honest_errors 是“单一失误即可解释”的候选；chance 是随便一个数字也能碰巧符合该解释的概率，
chance 越高，这个解释越没有说服力。没给 chance 的，看它能不能同时让几个数都对上。
"""
import argparse
import json
import math
import re
import sys
from fractions import Fraction as Fr

ALPHA = 0.05


# ---------- 分布函数 ----------

def _betacf(a, b, x):
    tiny = 1e-300
    c, d = 1.0, 1 - (a + b) * x / (a + 1)
    d = 1 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 1000):
        for num in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
                    -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
            d = 1 + num * d
            d = 1 / (d if abs(d) > tiny else tiny)
            c = 1 + num / c
            c = c if abs(c) > tiny else tiny
            h *= d * c
        if abs(d * c - 1) < 1e-14:
            break
    return h


def betainc(a, b, x):
    """正则化不完全 Beta 函数 I_x(a, b)。"""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                     + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1) / (a + b + 2):
        return front * _betacf(a, b, x) / a
    return 1 - front * _betacf(b, a, 1 - x) / b


def gammaincc(a, x):
    """正则化上不完全 Gamma 函数 Q(a, x)。"""
    if x <= 0:
        return 1.0
    front = math.exp(a * math.log(x) - x - math.lgamma(a))
    if x < a + 1:
        term = total = 1 / a
        k = a
        while abs(term) > abs(total) * 1e-16:
            k += 1
            term *= x / k
            total += term
        return 1 - front * total
    tiny = 1e-300
    b = x + 1 - a
    c, d = 1 / tiny, 1 / b
    h = d
    for i in range(1, 10000):
        an = -i * (i - a)
        b += 2
        d = an * d + b
        d = 1 / (d if abs(d) > tiny else tiny)
        c = b + an / c
        c = c if abs(c) > tiny else tiny
        h *= d * c
        if abs(d * c - 1) < 1e-15:
            break
    return front * h


def p_t(t, df):
    return betainc(df / 2, 0.5, df / (df + t * t))


def p_f(f, d1, d2):
    return betainc(d2 / 2, d1 / 2, d2 / (d2 + d1 * f)) if f > 0 else 1.0


def p_chi2(x, df):
    return gammaincc(df / 2, x / 2)


def p_z(z):
    return math.erfc(abs(z) / math.sqrt(2))


def p_r(r, df):
    return 0.0 if abs(r) >= 1 else p_t(r * math.sqrt(df / (1 - r * r)), df)


# ---------- 四舍五入与 p 值比较 ----------

def decimals(s):
    s = str(s).strip()
    return len(s.split(".")[1]) if "." in s else 0


def half(s):
    """报告值的舍入半宽：3.47 -> 0.005"""
    return Fr(1, 2 * 10 ** decimals(s))


def frac(s):
    s = str(s).strip().replace("−", "-")
    return Fr("0" + s if s.startswith(".") else s)


def parse_p(s):
    m = re.fullmatch(r"\s*[pP]?\s*([<>=≤≥])?\s*(\d*\.?\d+)\s*", str(s))
    if not m:
        raise ValueError(f"看不懂的 p 值：{s!r}，请写成 '=0.036' 或 '<0.05'")
    return {"≤": "<", "≥": ">", None: "="}.get(m[1], m[1]), m[2]


def p_matches(op, val, lo, hi):
    v, h = float(frac(val)), float(half(val))
    if op == "=":
        return lo <= v + h and hi >= v - h
    return lo <= v if op == "<" else hi >= v


def compare_p(op, val, lo, hi):
    """报告的 p 与重算区间 [lo, hi] 比较。返回 (是否一致, 显著性结论是否翻转)。"""
    if p_matches(op, val, lo, hi):
        return True, False
    v = float(frac(val))
    said_sig = v <= ALPHA if op != ">" else False
    said_ns = v >= ALPHA if op == ">" else v > ALPHA and op == "="
    return False, (said_sig and lo > ALPHA) or (said_ns and hi < ALPHA)


def result(check, status, **kw):
    return {"check": check, "status": status, **{k: v for k, v in kw.items() if v not in (None, [])}}


def g(x):
    return float(f"{float(x):.4g}")


# ---------- GRIM / GRIMMER / 百分比 ----------

def grim_fits(mean, h, units):
    return math.floor((mean + h) * units) >= math.ceil((mean - h) * units)


def grim_chance(d, units):
    """随便一个 d 位小数的均值，碰巧能通过的概率。"""
    return min(1.0, units / 10 ** d)


def swaps(s):
    """相邻两位数字写反的所有变体。"""
    out = []
    for i in range(len(s) - 1):
        j = i + 1 if s[i + 1] != "." else i + 2
        if s[i].isdigit() and j < len(s) and s[j].isdigit() and s[i] != s[j]:
            c = list(s)
            c[i], c[j] = c[j], c[i]
            out.append("".join(c))
    return out


def grim_errors(s, n, items):
    mean, h, d, units = frac(s), half(s), decimals(s), n * items
    honest_errors = []
    near = list(range(max(1, math.ceil(n * 0.8)), n))
    ok = [k for k in near if grim_fits(mean, h, k * items)]
    if ok:
        miss = 1.0
        for k in near:
            miss *= 1 - grim_chance(d, k * items)
        honest_errors.append({"error": "有缺失值，实际 n 更小", "fits": f"n={ok[-1]}" + (f" 等 {len(ok)} 个取值" if len(ok) > 1 else ""),
                      "chance": g(1 - miss), "verify": "查脚注、流程图或自由度里的实际 n"})
    if math.ceil(mean * units) < (mean + 2 * h) * units:
        honest_errors.append({"error": "直接截断小数，没有四舍五入", "fits": s, "chance": g(grim_chance(d, units)),
                      "verify": "看同一张表的其他数字是否也像截断"})
    sw = swaps(s)
    ok = [v for v in sw if grim_fits(frac(v), h, units)]
    if ok:
        honest_errors.append({"error": "相邻数字写反", "fits": " / ".join(ok),
                      "chance": g(1 - (1 - grim_chance(d, units)) ** len(sw)), "verify": "看正文、摘要或图里有没有另一个版本"})
    if items == 1 and grim_fits(mean, h, units * 2):
        honest_errors.append({"error": "量表可以打半分，或由两题平均而来", "fits": "items=2", "chance": g(grim_chance(d, units * 2)),
                      "verify": "查方法部分的量表说明"})
    return honest_errors


def grim(mean, n, items=1, **_):
    s, n, items = str(mean), int(n), int(items)
    units, d = n * items, decimals(s)
    if units >= 10 ** d:
        return result("grim", "not_testable", detail=f"n×题数={units}，{d} 位小数下任何均值都能通过")
    m, h = frac(s), half(s)
    power = g(1 - units / 10 ** d)
    if grim_fits(m, h, units):
        return result("grim", "consistent", detail=f"均值 {s} 在 n={n} 下可能出现", power=power)
    k = round(m * units)
    near = sorted({f"{float(Fr(j, units)):.{d}f}" for j in (k - 1, k, k + 1)})
    return result("grim", "inconsistent", power=power, honest_errors=grim_errors(s, n, items),
                  detail=f"数据是整数时，n={n} 算不出均值 {s}；最接近的可能值是 {'、'.join(near)}",
                  assumes="原始数据是整数（计数、Likert 题、整岁年龄）。连续测量值不适用。")


def _grimmer_ok(m, hm, sd_lo, sd_hi, n, k, scale, denom):
    """整数 y=k·x。平方和 Q 必须是整数、与总和同奇偶，且落在可实现的范围内。"""
    for S in range(math.ceil((m - hm) * n * k), math.floor((m + hm) * n * k) + 1):
        base = Fr(S * S, n)
        lo, hi = denom * (sd_lo * k) ** 2 + base, denom * (sd_hi * k) ** 2 + base
        a, r = divmod(S, n)
        lo = max(lo, (n - r) * a * a + r * (a + 1) ** 2)
        if scale:
            mn, mx = (int(v * k) for v in scale)
            if not mn * n <= S <= mx * n:
                continue
            if mx > mn:
                q, rest = divmod(S - mn * n, mx - mn)
                top = q * mx * mx + ((mn + rest) ** 2 + (n - q - 1) * mn * mn if q < n else 0)
                hi = min(hi, top)
        q = math.ceil(lo)
        q += (q - S) % 2
        if q <= hi:
            return True
    return False


def grimmer(mean, sd, n, items=1, scale=None, **_):
    first = grim(mean, n, items)
    if first["status"] == "inconsistent":
        return {**first, "check": "grimmer", "note": "均值这一步就没通过"}
    n, k, m, s = int(n), int(items), frac(mean), frac(sd)
    hm, hs = half(mean), half(sd)
    scale = [frac(v) for v in scale] if scale else None
    lo, hi = max(Fr(0), s - hs), s + hs
    if _grimmer_ok(m, hm, lo, hi, n, k, scale, n - 1):
        width = (n - 1) * k * k * (hi * hi - lo * lo)
        if width >= 2 and not scale:
            return result("grimmer", "not_testable", detail="在这个 n 和小数位数下，几乎任何 SD 都能通过")
        return result("grimmer", "consistent", detail=f"均值 {mean}、SD {sd} 在 n={n} 下没有发现矛盾")
    honest_errors = []
    if _grimmer_ok(m, hm, lo, hi, n, k, scale, n):
        honest_errors.append({"error": "SD 用了总体公式（除以 n）", "fits": f"SD={sd}", "verify": "看其他组是否也只在除以 n 时成立"})
    ok = [v for v in swaps(str(sd)) if _grimmer_ok(m, hm, max(Fr(0), frac(v) - hs), frac(v) + hs, n, k, scale, n - 1)]
    if ok:
        honest_errors.append({"error": "SD 相邻数字写反", "fits": " / ".join(ok), "verify": "看正文或图注里有没有另一个版本"})
    return result("grimmer", "inconsistent", honest_errors=honest_errors,
                  detail=f"均值 {mean} 可以，但配上 SD {sd}、n={n}" + (f"、量表 {float(scale[0]):g}–{float(scale[1]):g}" if scale else "") + " 就不可能",
                  assumes="原始数据是整数，且 SD 用 n−1 计算。")


def percent(pct, n, count=None, **_):
    s, n = str(pct).rstrip("%"), int(n)
    m, h = frac(s) / 100, half(s) / 100
    if count is not None:
        ok = abs(Fr(int(count), n) - m) <= h
        if ok:
            return result("percent", "consistent", detail=f"{count}/{n} = {s}%")
        honest_errors = [{"error": "分母不是报告的 n", "fits": f"分母 {k}", "verify": "看是否排除了缺失"}
                 for k in range(max(1, int(count), math.ceil(n * .8)), n) if abs(Fr(int(count), k) - m) <= h]
        return result("percent", "inconsistent", detail=f"{count}/{n} = {100 * int(count) / n:.{decimals(s) + 1}f}%，不是 {s}%", honest_errors=honest_errors)
    if n >= 100 * 10 ** decimals(s):
        return result("percent", "not_testable", detail=f"n={n} 太大，{s}% 总能凑出来")
    if grim_fits(m, h, n):
        return result("percent", "consistent", detail=f"{s}% 可以是 {round(m * n)}/{n}")
    near = [k for k in range(max(1, math.ceil(n * .8)), n) if grim_fits(m, h, k)]
    honest_errors = [{"error": "分母不是报告的 n（缺失或排除）", "fits": "分母 " + "、".join(map(str, near[-5:])), "verify": "找实际分母"}] if near else []
    return result("percent", "inconsistent", detail=f"n={n} 时没有任何整数人数能得到 {s}%", honest_errors=honest_errors)


# ---------- t 检验 / 置信区间 ----------

def _t_range(m1, s1, n1, m2, s2, n2, welch, sem=False):
    d, hd = abs(frac(m1) - frac(m2)), half(m1) + half(m2)
    dlo, dhi = float(max(Fr(0), d - hd)), float(d + hd)

    def se_df(sign):
        a = max(1e-12, float(frac(s1) + sign * half(s1))) * (math.sqrt(n1) if sem else 1)
        b = max(1e-12, float(frac(s2) + sign * half(s2))) * (math.sqrt(n2) if sem else 1)
        va, vb = a * a / n1, b * b / n2
        if welch:
            return math.sqrt(va + vb), (va + vb) ** 2 / (va * va / (n1 - 1) + vb * vb / (n2 - 1))
        sp = ((n1 - 1) * a * a + (n2 - 1) * b * b) / (n1 + n2 - 2)
        return math.sqrt(sp * (1 / n1 + 1 / n2)), n1 + n2 - 2
    (se_hi, df_hi), (se_lo, df_lo) = se_df(1), se_df(-1)
    tlo, thi = dlo / se_hi, dhi / se_lo
    return tlo, thi, p_t(thi, df_lo), p_t(tlo, df_hi)


def ttest(m1, sd1, n1, m2, sd2, n2, p, t=None, **_):
    n1, n2 = int(n1), int(n2)
    op, val = parse_p(p)
    args = (m1, sd1, n1, m2, sd2, n2)
    runs = {name: _t_range(*args, welch=w) for name, w in (("Student", False), ("Welch", True))}

    def fits(r):
        """p 对得上；论文给了 t 值时，t 也要对得上。"""
        return p_matches(op, val, r[2], r[3]) and (t is None or p_matches("=", str(t).lstrip("-−"), r[0], r[1]))
    for name, r in runs.items():
        tlo, thi, plo, phi = r
        if fits(r):
            return result("ttest", "consistent", detail=f"{name} t={tlo:.2f}–{thi:.2f}，p={plo:.2g}–{phi:.2g}，与 p{op}{val} 相符")
    tlo, thi, plo, phi = runs["Student"]
    honest_errors = []
    # 标着 SD 的数字其实是 SEM：真实 SD 更大，p 会更大
    for i, name in ((0, "第一组均值"), (1, "第一组 SD"), (3, "第二组均值"), (4, "第二组 SD")):
        for alt in swaps(str(args[i])):
            new = args[:i] + (alt,) + args[i + 1:]
            if t is not None and float(frac(alt)) > 0 and any(fits(_t_range(*new, welch=w)) for w in (False, True)):
                honest_errors.append({"error": f"{name}相邻数字写反", "fits": f"{args[i]} 应为 {alt}，改后 t 和 p 都对得上",
                              "verify": "看正文、摘要或图里有没有另一个版本"})
    for w in (False, True):
        sem = _t_range(*args, welch=w, sem=True)
        if fits(sem):
            as_sem = sem[2:]
            honest_errors.append({"error": "标为 SD 的数字其实是 SEM", "fits": f"按 SEM 重算 p={as_sem[0]:.2g}–{as_sem[1]:.2g}",
                          "verify": "看其他表格的 SD 量级、图中误差线说明"})
            break
    if p_matches(op, val, plo / 2, phi / 2):
        honest_errors.append({"error": "用了单侧检验但没写", "fits": f"单侧 p={plo / 2:.2g}–{phi / 2:.2g}", "verify": "查统计方法；事后改单侧不属于一般差错"})
    return result("ttest", "inconsistent", decision_flip=compare_p(op, val, plo, phi)[1] or None, honest_errors=honest_errors,
                  detail=f"按均值/SD/n 重算 t={tlo:.2f}–{thi:.2f}，p={plo:.2g}–{phi:.2g}，论文写 " + (f"t={t}，" if t is not None else "") + f"p{op}{val}",
                  assumes="两组独立样本、未做校正。配对设计、协变量调整、多重比较校正或非参数检验会得到不同的 p。")


def ci(est, lo, hi, p=None, kind="diff", **_):
    e, a, b = (float(frac(v)) for v in (est, lo, hi))
    he, ha, hb = (float(half(v)) for v in (est, lo, hi))
    if kind == "ratio":
        if a - ha <= 0:
            return result("ci", "not_testable", detail="比值的下限舍入后可能为 0，无法取对数")
        f = math.log
    else:
        def f(x):
            return x
    if not a - ha <= e + he or not e - he <= b + hb:
        return result("ci", "inconsistent", detail=f"点估计 {est} 不在区间 [{lo}, {hi}] 内",
                      honest_errors=[{"error": "抄错一个数或正负号", "fits": "", "verify": "对照正文、摘要和森林图"}])
    mid_lo, mid_hi = (f(a - ha) + f(b - hb)) / 2, (f(a + ha) + f(b + hb)) / 2
    problems = []
    if f(e + he) < mid_lo or f(e - he) > mid_hi:
        problems.append(f"点估计 {est} 不在区间中点上（{'对数尺度' if kind == 'ratio' else '线性尺度'}）")
    flip = None
    if p is not None:
        op, val = parse_p(p)
        se_lo = max(1e-12, (f(b - hb) - f(a + ha)) / 3.919928)
        se_hi = (f(b + hb) - f(a - ha)) / 3.919928
        c1, c2 = f(e - he), f(e + he)
        near = 0.0 if c1 <= 0 <= c2 else min(abs(c1), abs(c2))
        plo, phi = p_z(max(abs(c1), abs(c2)) / se_lo), p_z(near / se_hi)
        ok, fl = compare_p(op, val, plo, phi)
        if not ok:
            problems.append(f"由区间反推 p≈{plo:.2g}–{phi:.2g}，论文写 p{op}{val}")
            flip = fl or None
    if problems:
        return result("ci", "inconsistent", detail="；".join(problems), decision_flip=flip,
                      assumes="95% 区间、正态近似。小样本 t 区间、精确法、bootstrap 或轮廓似然区间本来就不对称，p 也会有偏差。")
    return result("ci", "consistent", detail="点估计、区间" + ("和 p " if p is not None else "") + "互相吻合")


# ---------- 从正文抓检验结果重算 p ----------

NUM = r"(-?\d*\.?\d+)"
TAIL = r"\s*[,;]\s*(?:[^p;\n]{0,40}?[,;]\s*)?p\s*([<>=≤≥])\s*(\d*\.?\d+)"
PATTERNS = [
    ("t", re.compile(r"\bt\s*\(\s*(\d*\.?\d+)\s*\)\s*=\s*" + NUM + TAIL, re.I)),
    ("F", re.compile(r"\bF\s*\(\s*(\d*\.?\d+)\s*,\s*(\d*\.?\d+)\s*\)\s*=\s*" + NUM + TAIL)),
    ("r", re.compile(r"\br\s*\(\s*(\d+)\s*\)\s*=\s*" + NUM + TAIL)),
    ("chi2", re.compile(r"(?:[χΧ𝜒]|\bchi-?|\bX)\s*[²2]?\s*\(\s*(\d+)\s*(?:,\s*[Nn]\s*=\s*\d+\s*)?\)\s*=\s*" + NUM + TAIL, re.I)),
    ("z", re.compile(r"\bz\s*=\s*" + NUM + TAIL, re.I)),
]
NORMALIZE = str.maketrans({"（": "(", "）": ")", "，": ",", "；": ";", "＝": "=", "＜": "<", "＞": ">",
                           "−": "-", "–": "-", "\u00a0": " ", "\u2009": " ", "\u202f": " ", "*": "", "_": "", "$": "", "\n": " "})


def p_range(kind, dfs, stat):
    s, h = float(frac(stat)), float(half(stat))
    big, small = abs(s) + h, max(0.0, abs(s) - h)
    fn = {"t": lambda x: p_t(x, dfs[0]), "F": lambda x: p_f(x, *dfs), "r": lambda x: p_r(min(x, 1.0), dfs[0]),
          "chi2": lambda x: p_chi2(x, dfs[0]), "z": p_z}[kind]
    return fn(big), fn(small)


def check_text(raw):
    text, out = raw.translate(NORMALIZE), []
    for kind, pat in PATTERNS:
        for m in pat.finditer(text):
            *dfs, stat, op, val = m.groups()
            op = {"≤": "<", "≥": ">"}.get(op, op)
            lo, hi = p_range(kind, [float(x) for x in dfs], stat)
            ok, flip = compare_p(op, val, lo, hi)
            honest_errors = []
            if not ok and kind in "trz" and p_matches(op, val, lo / 2, hi / 2):
                honest_errors.append({"error": "单侧检验没有说明", "fits": f"单侧 p={lo / 2:.3g}–{hi / 2:.3g}", "verify": "查统计方法"})
            if not ok and op == "=" and p_matches("<", val, lo, hi):
                honest_errors.append({"error": "把“<”写成了“=”", "fits": f"p<{val}", "verify": "看其他 p 值的写法"})
            out.append((m.start(), result("text", "consistent" if ok else "inconsistent", loc=m[0].strip(),
                                          detail=f"重算 p={lo:.3g}–{hi:.3g}", decision_flip=flip or None, honest_errors=honest_errors)))
    return [r for _, r in sorted(out, key=lambda x: x[0])]


CHECKS = {"grim": grim, "grimmer": grimmer, "percent": percent, "ttest": ttest, "ci": ci}


def run_batch(items):
    out = []
    for i, it in enumerate(items):
        try:
            r = CHECKS[it["check"]](**{k: v for k, v in it.items() if k not in ("check", "loc")})
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as e:
            r = {"check": it.get("check"), "status": "error", "detail": f"{type(e).__name__}: {e}"}
        out.append({"loc": it.get("loc", f"#{i}"), **r})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    spec = {
        "grim": (["mean", "n"], ["items"]), "grimmer": (["mean", "sd", "n"], ["items"]),
        "percent": (["pct", "n"], ["count"]), "ttest": (["m1", "sd1", "n1", "m2", "sd2", "n2", "p"], ["t"]),
        "ci": (["est", "lo", "hi"], ["p", "kind"]),
    }
    for name, (req, opt) in spec.items():
        sp = sub.add_parser(name)
        for a in req:
            sp.add_argument(f"--{a}", required=True)
        for a in opt:
            sp.add_argument(f"--{a}", default=argparse.SUPPRESS)
        if name == "grimmer":
            sp.add_argument("--scale", nargs=2, default=None)
    for name in ("text", "batch"):
        sub.add_parser(name).add_argument("file", help="文件路径，- 表示标准输入")
    a = vars(ap.parse_args(argv))
    cmd = a.pop("cmd")
    if cmd in ("text", "batch"):
        raw = sys.stdin.read() if a["file"] == "-" else open(a["file"], encoding="utf-8").read()
        res = check_text(raw) if cmd == "text" else run_batch(json.loads(raw))
        summary = {}
        for r in res:
            summary[r["status"]] = summary.get(r["status"], 0) + 1
        out = {"summary": summary, "results": res}
        if cmd == "text" and not res:
            out["note"] = "没有抓到标准写法的检验结果。这不代表没问题，请人工整理成 batch 输入。"
    else:
        out = CHECKS[cmd](**a)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
