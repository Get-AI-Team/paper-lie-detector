#!/usr/bin/env python3
"""核对参考文献：是否存在、标题是否对得上、是否已撤稿。只依赖 Python 标准库，需要联网。

用法：check_refs.py refs.json [--paper-date 2024-05]
  refs.json: [{"id": "12", "title": "...", "author": "Smith", "year": 2019, "doi": "10.xxxx/..."}, ...]
  title 与 doi 至少有一个；--paper-date 是论文发表（或投稿）时间，用来判断撤稿在引用之前还是之后。

会把参考文献的 DOI、标题、作者发给 api.crossref.org 和 doi.org。论文正文不会外发。

status：
  ok               找到且标题吻合
  retracted        已撤稿（timing 说明撤稿早于还是晚于本文）
  concern          有更正或关注声明
  title_mismatch   DOI 存在，但指向另一篇文章
  doi_not_found    这个 DOI 没有注册过
  not_in_crossref  没有 DOI，且 Crossref 里没有相近标题（中文期刊、图书、学位论文常见，不等于虚构）
  check_manually   DOI 由其他机构注册，取不到标题
  lookup_failed    网络或服务出错，没有查到结果，不能当作有问题
"""
import argparse
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from difflib import SequenceMatcher

UA = "paper-lie-detector/0.1"
BAD = {"retraction", "withdrawal", "removal", "partial_retraction"}


def fetch(url, accept="application/json"):
    """返回 JSON；404 返回 None；其他错误抛出 OSError。"""
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
            with urllib.request.urlopen(req, timeout=25) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code not in (429, 500, 502, 503, 504) or attempt == 2:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise
        time.sleep(2 * (attempt + 1))


def norm(t):
    t = unicodedata.normalize("NFKC", re.sub(r"<[^>]+>", "", t or "")).lower()
    t = re.sub(r"^\s*(retracted( article)?|withdrawn|removed)\s*[:：]", "", t)
    return "".join(c for c in t if c.isalnum())


def similar(a, b):
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    if min(len(a), len(b)) >= 20 and (a.startswith(b) or b.startswith(a)):
        return 1.0  # 只差副标题
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def clean_doi(d):
    d = re.sub(r"^\s*(https?://(dx\.)?doi\.org/|doi:\s*)", "", d or "", flags=re.I)
    return d.strip().rstrip(".,;")


def title_score(cited, m):
    """题名带不带副标题都算对。"""
    return max(similar(cited, crossref_info(m)["title"]), similar(cited, (m.get("title") or [""])[0]))


def crossref_info(m):
    title = (m.get("title") or [""])[0]
    sub = (m.get("subtitle") or [""])[0]
    year = ((m.get("issued") or {}).get("date-parts") or [[None]])[0][0]
    return {"title": f"{title}: {sub}" if sub and norm(sub) not in norm(title) else title, "year": year, "doi": m.get("DOI")}


def notices(m):
    out = []
    for u in m.get("updated-by") or []:
        parts = ((u.get("updated") or {}).get("date-parts") or [[]])[0]
        out.append({"type": u.get("type"), "date": "-".join(f"{p:02d}" for p in parts), "notice_doi": u.get("DOI"), "source": u.get("source")})
    return out


def judge_notices(m, out, paper_date):
    ns = notices(m)
    bad = [n for n in ns if n["type"] in BAD]
    if not bad and re.match(r"\s*(retracted|withdrawn)\b", (m.get("title") or [""])[0], re.I):
        bad = [{"type": "retraction", "date": "", "notice_doi": None, "source": "标题标注"}]
    if bad:
        out.update(status="retracted", notices=bad)
        when = bad[0]["date"]
        if paper_date and when:
            k = min(len(when), len(paper_date))
            out["timing"] = "撤稿早于本文" if when[:k] < paper_date[:k] else "撤稿不早于本文，引用时可能还没撤"
    elif ns:
        out.update(status="concern", notices=ns)
    return out


def check(ref, paper_date=None):
    out = {"id": ref.get("id"), "cited": {k: ref[k] for k in ("title", "year", "doi") if ref.get(k)}}
    title, doi = ref.get("title", ""), clean_doi(ref.get("doi"))
    try:
        if doi:
            q = urllib.parse.quote(doi, safe="/")
            data = fetch(f"https://api.crossref.org/works/{q}")
            if data:
                m = data["message"]
                found = crossref_info(m)
            else:
                m = {}
                ra = (fetch(f"https://doi.org/doiRA/{q}") or [{}])[0]
                if "RA" not in ra:
                    out.update(status="doi_not_found", detail=ra.get("status", "未注册"))
                    return add_title_hint(out, ref)
                csl = {}
                try:
                    csl = fetch(f"https://doi.org/{q}", "application/vnd.citationstyles.csl+json") or {}
                except (OSError, ValueError):
                    pass
                found = {"title": csl.get("title") or "", "doi": doi, "registrar": ra["RA"]}
                if not found["title"]:
                    out.update(status="check_manually", found=found, detail=f"DOI 由 {ra['RA']} 注册，请打开 https://doi.org/{doi} 核对")
                    return out
            out["found"] = found
            if title:
                out["similarity"] = round(title_score(title, m) if m else similar(title, found["title"]), 2)
                if out["similarity"] < 0.75:
                    out["status"] = "title_mismatch"
                    return add_title_hint(out, ref)
            out["status"] = "ok"
            return judge_notices(m, out, paper_date)
        if not title:
            return {**out, "status": "check_manually", "detail": "没有标题也没有 DOI"}
        best, s = search(ref)
        if s >= 0.85:
            out.update(status="ok", found=crossref_info(best), similarity=round(s, 2))
            return judge_notices(best, out, paper_date)
        out.update(status="not_in_crossref", detail="请再查 PubMed、OpenAlex、Google Scholar；中文文献查知网、万方")
        if s >= 0.6:
            out.update(closest=crossref_info(best), similarity=round(s, 2))
        return out
    except (OSError, ValueError, KeyError) as e:
        return {**out, "status": "lookup_failed", "detail": f"{type(e).__name__}: {e}"}


def search(ref):
    q = urllib.parse.urlencode({"query.bibliographic": f"{ref['title']} {ref.get('author', '')}".strip(), "rows": 5})
    items = (fetch(f"https://api.crossref.org/works?{q}") or {}).get("message", {}).get("items", [])
    scored = [(title_score(ref["title"], m), i, m) for i, m in enumerate(items)]
    if not scored:
        return None, 0.0
    s, _, m = max(scored, key=lambda x: (x[0], -x[1]))
    return m, s


def add_title_hint(out, ref):
    """DOI 有问题时按标题再查一次：标题真实存在，多半只是 DOI 抄错。"""
    if ref.get("title"):
        best, s = search(ref)
        if s >= 0.85:
            out["title_exists_as"] = crossref_info(best)
            out["hint"] = "标题真实存在，像是 DOI 写错"
        else:
            out["hint"] = "按标题在 Crossref 也查不到，请换其他数据库确认"
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", help="refs.json，- 表示标准输入")
    ap.add_argument("--paper-date", help="YYYY 或 YYYY-MM 或 YYYY-MM-DD")
    a = ap.parse_args(argv)
    refs = json.loads(sys.stdin.read() if a.file == "-" else open(a.file, encoding="utf-8").read())
    res = []
    for i, ref in enumerate(refs):
        if i:
            time.sleep(0.2)
        res.append(check(ref, a.paper_date))
    summary = {}
    for r in res:
        summary[r["status"]] = summary.get(r["status"], 0) + 1
    print(json.dumps({"summary": summary, "results": res}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
