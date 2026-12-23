#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless", "pypdfium2", "openpyxl", "xlrd"]
# ///
"""批量查一个人或一个机构的公开论文：找论文、下载全文、逐篇检查，再跨论文比对。

  uv run batch.py who "姓名" [--org "机构"]     列出候选人，先确认是哪一位
  uv run batch.py who --org "机构"              列出候选机构
  uv run batch.py fetch 目录 --orcid 0000-...   按 ORCID 找论文并下载（最准）
  uv run batch.py fetch 目录 --openalex A123    按 OpenAlex 作者编号
  uv run batch.py fetch 目录 --name "英文名" --org "机构英文名"
  uv run batch.py fetch 目录 --org "机构英文名" [--ror https://ror.org/...]
  uv run batch.py check 目录                    检查，写出 目录/scan.json

fetch 可加 --max 篇数、--from 起始年、--to 截止年。--orcid、--openalex 和 --name 可以一起给，结果会合并。
数据来自 arXiv、Europe PMC、ORCID、OpenAlex、PMC 开放全文和 Retraction Watch。只下载公开论文，不绕付费墙。
arXiv 不标作者单位：只有姓名对得上的，要在论文首页看到 --org，或有两位以上共同的合作者，才算这个人的。
OpenAlex 的免费额度按网络共用，用完时可设环境变量 OPENALEX_API_KEY，没有也能跑。
scan.json 里都是线索，不是结论：复核之后写 review.json，再用 make_report.py 出报告。
"""
import argparse
import csv
import html
import json
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import date
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_data as cd  # noqa: E402
import check_stats as cs  # noqa: E402
from check_refs import UA, clean_doi, fetch, norm  # noqa: E402

S3 = "https://pmc-oa-opendata.s3.amazonaws.com"
EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
RW_URL = "https://gitlab.com/crossref/retraction-watch-data/-/raw/main/retraction_watch.csv"
MB = 1_000_000
MAX_FILE, MAX_IMAGES, MAX_DATA = 25 * MB, 30, 12
IMG = (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".gif")
DATA = (".xlsx", ".xlsm", ".xls", ".csv", ".tsv")
NOT_PAPER = re.compile(r"^\W*(correction|corrigendum|erratum|retraction|withdrawal|expression of concern|author correction|publisher correction|editorial note)\b(?!.*\bof the\b.*\bstudy\b)", re.I)
MIN_TEXTURE = 0.7
FABRICATED = {"uniform_random", "constant_difference", "constant_ratio", "same_decimals", "repeated_run", "duplicate_rows"}  # 指向数据伪造的线索，最先复核
WORKERS = max(1, min(6, (os.cpu_count() or 2) - 2))

# 翻译软件洗稿留下的怪词（正常说法），出自 Cabanac 等人整理的 tortured phrases
TORTURED = {
    "counterfeit consciousness": "artificial intelligence", "profound learning model": "deep learning model", "irregular timberland": "random forest",
    "irregular woodland": "random forest", "bosom peril": "breast cancer", "bosom malignancy": "breast cancer", "bosom disease": "breast cancer",
    "colossal information": "big data", "enormous information": "big data", "flag to commotion": "signal to noise", "signal to commotion": "signal to noise",
    "fake neural organization": "artificial neural network", "counterfeit neural": "artificial neural", "haze figuring": "cloud computing",
    "leftover vitality": "remaining energy", "mean square blunder": "mean square error", "credulous bayes": "naive Bayes", "gullible bayes": "naive Bayes",
    "kidney disappointment": "kidney failure", "lactose bigotry": "lactose intolerance", "invulnerable framework": "immune system", "arbitrary get right of passage": "random access",
}
AI_LEFT = ["as an ai language model", "as a large language model", "regenerate response", "my knowledge cutoff", "i cannot fulfill", "certainly, here is", "certainly! here"]


def log(*a):
    print(*a, file=sys.stderr, flush=True)


# ---------- 名字 ----------

def tokens(name):
    s = unicodedata.normalize("NFKD", name or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"[-‐‑–'’`]", "", s)
    return re.findall(r"[^\W\d_]+", s)


def same_name(a, b):
    """full：全名对得上（不管姓和名的先后）；initial：只有姓和首字母对得上；空：不是同一个名字。"""
    ta, tb = tokens(a), tokens(b)
    la, lb = [t for t in ta if len(t) > 1 or ord(t[0]) > 0x2E80], [t for t in tb if len(t) > 1 or ord(t[0]) > 0x2E80]
    if not ta or not tb:
        return ""

    def forms(t):
        return {"".join(t), "".join(t[-1:] + t[:-1]), "".join(t[1:] + t[:1])}
    if len(la) > 1 or len(lb) > 1 or (la and ord(la[0][0]) > 0x2E80):
        if la and lb and forms(la) & forms(lb):
            return "full"
        if len(la) > 1 and len(lb) > 1 and {la[0], la[-1]} == {lb[0], lb[-1]}:
            return "full"
    for x, y in ((ta, tb), (tb, ta)):
        ly = [t for t in y if len(t) > 1]
        if len(ly) == 1 and len(y) > 1 and ly[0] in x:  # y 只有姓加首字母
            rest = [t[0] for t in x if t != ly[0]]
            if rest and rest[0] == next(t[0] for t in y if t != ly[0]):
                return "initial"
    return ""


def has_org(text, org):
    """org 可以用分号隔开写几个单位，对上一个就算。"""
    have = set(tokens(text))
    return any(all(t in have for t in tokens(o) if t not in ("the", "of", "and")) for o in org.split(";") if tokens(o))


def aff(org):
    return "(" + " OR ".join(f'AFF:"{o.strip()}"' for o in org.split(";") if o.strip()) + ")"


# ---------- arXiv ----------

ARXIV_ID = r"(\d{4}\.\d{4,5}|[a-z][a-z.-]+/\d{7})"
ATOM = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}
ARXIV_LOCK, ARXIV_LAST = threading.Lock(), [0.0]


def arxiv_id(s):
    m = re.search(r"(?:arxiv[.:/\s]*|arxiv\.org/(?:abs|pdf)/)" + ARXIV_ID, s or "", re.I)
    return m[1].lower() if m else ""


def arxiv_get(url):
    """arXiv 要求相邻两次请求至少隔 3 秒，且一次只开一个连接。"""
    with ARXIV_LOCK:
        for attempt in range(3):
            time.sleep(max(0, ARXIV_LAST[0] + 3 - time.time()))
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=45) as r:
                    return r.read(80 * MB)
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return b""
                if attempt == 2:
                    raise
                time.sleep(12 * (attempt + 1) if e.code in (429, 503) else 0)  # 被限流，多等一会儿
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                if attempt == 2:
                    raise
            finally:
                ARXIV_LAST[0] = time.time()


def arxiv_feed(raw):
    """Atom 转成论文列表。ORCID 作者页和搜索接口的格式相同。"""
    out = []
    for e in ET.fromstring(raw).iterfind("a:entry", ATOM) if raw else []:
        text = lambda tag: re.sub(r"\s+", " ", e.findtext(tag, "", ATOM)).strip()
        m = re.search(r"abs/" + ARXIV_ID + r"(v\d+)?", text("a:id"))
        if m:
            out.append({"title": text("a:title"), "doi": clean_doi(text("x:doi").split(" ")[0]).lower() or f"10.48550/arxiv.{m[1].lower()}", "pmid": "", "pmcid": "", "arxiv": m[1].lower(), "arxiv_v": m[2] or "v1",
                        "arxiv_note": re.sub(r"\b(.{25,}?\.)( \1)+", r"\1", text("x:comment"))[:600], "arxiv_cat": (c.get("term") if (c := e.find("x:primary_category", ATOM)) is not None else ""),
                        "year": int(text("a:published")[:4] or 0) or None, "journal": text("x:journal_ref") or "arXiv", "preprint": not text("x:journal_ref"),
                        "authors": [n for a in e.iterfind("a:author", ATOM) for n in re.split(r",\s*| and ", re.sub(r"\s+", " ", a.findtext("a:name", "", ATOM)).strip()) if n]})
    return out


def arxiv_search(name, limit):
    t = tokens(name)
    q = f'au:"{name}"' + (f' OR au:"{" ".join(t[-1:] + t[:-1])}"' if len(t) > 1 else "")
    raw = arxiv_get("https://export.arxiv.org/api/query?" + urllib.parse.urlencode({"search_query": q, "max_results": limit, "sortBy": "submittedDate", "sortOrder": "descending"}))
    m = re.search(rb"totalResults[^>]*>(\d+)", raw)
    return int(m[1]) if m else 0, [p for p in arxiv_feed(raw) if any(same_name(name, a) == "full" for a in p["authors"])]


def arxiv_by_id(ids):
    got = {}
    for i in range(0, len(ids), 100):
        for p in arxiv_feed(arxiv_get("https://export.arxiv.org/api/query?" + urllib.parse.urlencode({"id_list": ",".join(ids[i:i + 100]), "max_results": 100}))):
            got[p["arxiv"]] = p
    return got


def arxiv_pdf(p, path):
    """先从 arXiv 官方放在 Google 云上的批量副本下载，没有再找 arXiv 本站。"""
    aid, v = p["arxiv"], p.get("arxiv_v") or "v1"
    cat, num = aid.split("/") if "/" in aid else ("arxiv", aid)
    try:
        download(f"https://storage.googleapis.com/arxiv-dataset/arxiv/{cat}/pdf/{num[:4]}/{num}{v}.pdf", path)
    except (OSError, ValueError):
        raw = arxiv_get(f"https://export.arxiv.org/pdf/{aid}")
        if not raw.startswith(b"%PDF"):
            raise OSError("arXiv 没有给出 PDF") from None
        Path(path).write_bytes(raw)


def confirm_arxiv(papers, org, out, limit):
    """只凭姓名在 arXiv 找到的论文，逐篇确认是不是这个人。返回（确认的，没确认的）。"""
    sure, maybe = [p for p in papers if p["matches"] != ["arxiv_name"]], [p for p in papers if p["matches"] == ["arxiv_name"]]
    known = Counter(" ".join(tokens(n)) for p in sure for n in set(p.get("authors") or []))
    skipped, maybe = maybe[limit:], maybe[:limit]
    pages = out / "arxiv"
    pages.mkdir(parents=True, exist_ok=True)

    def on_page(p):
        f = pages / f"{p['arxiv'].replace('/', '_')}.pdf"
        try:
            arxiv_pdf(p, f)
            return has_org(pdf_text(f, 2)[:6000], org)
        except Exception as e:  # 下载失败和坏 PDF 都按没确认处理
            log(f"arXiv {p['arxiv']} 没能确认：{e}")
            return False
    if org and maybe:
        log(f"在首页核对 {len(maybe)} 篇 arXiv 论文的单位…")
        with ThreadPoolExecutor(8) as pool:
            for p, ok in zip(maybe, pool.map(on_page, maybe)):
                if ok:
                    p["matches"].append("arxiv_page")
                    known.update(" ".join(tokens(n)) for n in set(p["authors"]))
    subject = max(known, key=known.get, default="")  # 出现最多的就是本人
    for p in maybe:
        if len(p["matches"]) == 1 and sum(known[" ".join(tokens(n))] > 0 for n in set(p["authors"]) if " ".join(tokens(n)) != subject) >= 2:
            p["matches"].append("arxiv_coauthor")
    yes = [p for p in papers if p["matches"] != ["arxiv_name"]]
    return yes, [p for p in maybe if p["matches"] == ["arxiv_name"]] + skipped


# ---------- 数据源 ----------

def openalex(path, **q):
    key = os.environ.get("OPENALEX_API_KEY")
    if key:
        q["api_key"] = key
    try:
        return fetch(f"https://api.openalex.org/{path}?{urllib.parse.urlencode(q)}")
    except urllib.error.HTTPError as e:
        raise OSError("今天的免费额度用完了" if e.code == 429 else f"HTTP {e.code}") from None  # 不带网址，免得泄露密钥


def epmc(query, limit=200, core=False):
    out, cursor, total = [], "*", 0
    while len(out) < limit:
        d = fetch(f"{EPMC}?" + urllib.parse.urlencode({"query": query, "format": "json", "pageSize": min(200 if not core else 100, limit),
                                                      "resultType": "core" if core else "lite", "cursorMark": cursor})) or {}
        got = (d.get("resultList") or {}).get("result") or []
        total, out = d.get("hitCount", 0), out + got
        if not got or d.get("nextCursorMark") in (None, cursor):
            break
        cursor = d["nextCursorMark"]
    return total, out[:limit]


def from_epmc(r, match):
    j = r.get("journalTitle") or ((r.get("journalInfo") or {}).get("journal") or {}).get("title") or ("预印本" if r.get("source") == "PPR" else "")
    return {"title": html.unescape(re.sub(r"<[^>]+>", "", r.get("title") or "")).strip().rstrip("."), "doi": clean_doi(r.get("doi")).lower(), "pmid": r.get("pmid") or "",
            "pmcid": r.get("pmcid") or "", "year": int(r["pubYear"]) if str(r.get("pubYear", "")).isdigit() else None, "journal": j,
            "preprint": r.get("source") == "PPR", "match": match}


def from_openalex(w, match):
    loc, best, ids = w.get("primary_location") or {}, w.get("best_oa_location") or {}, w.get("ids") or {}
    return {"title": html.unescape(re.sub(r"<[^>]+>", "", w.get("title") or "")), "doi": clean_doi(w.get("doi")).lower(), "pmid": (ids.get("pmid") or "").rsplit("/", 1)[-1],
            "pmcid": "PMC" + re.sub(r"\D", "", ids["pmcid"]) if ids.get("pmcid") else "", "year": w.get("publication_year"),
            "arxiv": next((i for x in [{"landing_page_url": w.get("doi")}, *(w.get("locations") or [])] if (i := arxiv_id(x.get("landing_page_url")))), ""),
            "journal": (loc.get("source") or {}).get("display_name") or "", "preprint": w.get("type") == "preprint", "pdf": best.get("pdf_url") or "", "match": match}


def openalex_works(flt, limit, match, **extra):
    out, cursor, total = [], "*", 0
    while cursor and len(out) < limit:
        d = openalex("works", filter=flt, **{"per-page": 200}, cursor=cursor, **extra,
                     select="id,doi,title,publication_year,type,ids,primary_location,best_oa_location,locations") or {}
        total, cursor = (d.get("meta") or {}).get("count", 0), (d.get("meta") or {}).get("next_cursor")
        got = d.get("results") or []
        out += [from_openalex(w, match) for w in got]
        if not got:
            break
    return total, out[:limit]


def orcid_works(oid):
    d, out = fetch(f"https://pub.orcid.org/v3.0/{oid}/works") or {}, []
    for g in d.get("group") or []:
        w = g["work-summary"][0]
        ids = {e["external-id-type"]: e["external-id-value"] for e in (g.get("external-ids") or {}).get("external-id") or []}
        year = ((w.get("publication-date") or {}).get("year") or {}).get("value")
        out.append({"title": w["title"]["title"]["value"], "doi": clean_doi(ids.get("doi")).lower(), "pmid": ids.get("pmid", ""), "arxiv": arxiv_id("arxiv:" + ids["arxiv"].lower().replace("arxiv:", "")) if ids.get("arxiv") else "",
                    "pmcid": "PMC" + re.sub(r"\D", "", ids["pmc"]) if ids.get("pmc") else "", "year": int(year) if year else None,
                    "journal": (w.get("journal-title") or {}).get("value") or "", "preprint": w.get("type") == "preprint", "match": "orcid"})
    return out


@lru_cache(maxsize=1)
def retraction_watch():
    """整库约 70 MB，缓存一周。返回记录列表。"""
    f = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "paper-lie-detector" / "retraction_watch.csv"
    if not f.exists() or time.time() - f.stat().st_mtime > 7 * 86400:
        log("下载 Retraction Watch 撤稿库（约 70 MB，一周内不用再下）…")
        f.parent.mkdir(parents=True, exist_ok=True)
        try:
            download(RW_URL, f, 300 * MB)
        except OSError:
            if not f.exists():
                raise
    csv.field_size_limit(10 ** 8)
    with f.open(encoding="utf-8", errors="replace", newline="") as h:
        return list(csv.DictReader(h))


def rw_notice(r):
    m = re.match(r"(\d+)/(\d+)/(\d{4})", r["RetractionDate"] or "")
    return {"nature": r["RetractionNature"], "date": f"{m[3]}-{int(m[1]):02d}-{int(m[2]):02d}" if m else "",
            "reasons": [x.strip().lstrip("+") for x in (r["Reason"] or "").split(";") if x.strip()],
            "doi": clean_doi(r["RetractionDOI"]).lower() if (r["RetractionDOI"] or "").startswith("10.") else ""}


def rw_paper(r, match):
    year = re.search(r"\b(\d{4})\b", r["OriginalPaperDate"] or "")
    doi, pmid = r["OriginalPaperDOI"] or "", r["OriginalPaperPubMedID"] or ""
    return {"title": r["Title"], "doi": clean_doi(doi).lower() if doi.startswith("10.") else "", "pmid": pmid if pmid not in ("", "0") else "", "pmcid": "",
            "year": int(year[1]) if year else None, "journal": r["Journal"], "preprint": False, "match": match}


# ---------- who ----------

def who_person(name, org):
    out = {"query": {"name": name, "org": org}, "candidates": [], "problems": []}

    def oa():
        for a in (openalex("authors", search=name, **{"per-page": 15}) or {}).get("results") or []:
            if not any(same_name(name, n) for n in [a["display_name"], *(a.get("display_name_alternatives") or [])]):
                continue
            yield {"source": "OpenAlex", "name": a["display_name"], "openalex": a["id"].rsplit("/", 1)[-1], "orcid": (a.get("orcid") or "").rsplit("/", 1)[-1],
                   "papers": a["works_count"], "orgs": [i["display_name"] for i in a.get("last_known_institutions") or []],
                   "topics": [t["display_name"] for t in (a.get("topics") or [])[:3]]}

    def orcid():
        t = [x for x in tokens(name) if len(x) > 1] or tokens(name)
        pairs = {(t[0], t[-1]), (t[-1], t[0])}
        q = "(" + " OR ".join(f'(given-names:"{g}" AND family-name:"{f}")' for g, f in sorted(pairs)) + ")"
        if org:
            q += " AND (" + " OR ".join(f'affiliation-org-name:"{o.strip()}"' for o in org.split(";")) + ")"
        d = fetch("https://pub.orcid.org/v3.0/expanded-search/?" + urllib.parse.urlencode({"q": q, "rows": 15})) or {}
        for r in d.get("expanded-result") or []:
            yield {"source": "ORCID", "name": f"{r.get('given-names') or ''} {r.get('family-names') or ''}".strip(), "orcid": r["orcid-id"], "orgs": (r.get("institution-name") or [])[:5]}

    def pmc():
        total, rows = epmc(f'AUTH:"{name}"' + (f" AND {aff(org)}" if org else ""), 100, core=True)
        groups = defaultdict(lambda: [0, Counter(), Counter()])
        for r in rows:
            for a in (r.get("authorList") or {}).get("author") or []:
                if same_name(name, f"{a.get('firstName') or a.get('initials') or ''} {a.get('lastName') or ''}") != "full":
                    continue
                oid = (a.get("authorId") or {}).get("value", "")
                affs = [x["affiliation"] for x in (a.get("authorAffiliationDetailsList") or {}).get("authorAffiliation") or []]
                place = next((p.strip() for x in affs for p in x.split(",") if re.search(r"universi|institut|hospital|academy|college|centre|center", p, re.I)), "单位未写")
                g = groups[oid or place]
                g[0] += 1
                g[1][place] += 1
                g[2][r.get("pubYear")] += 1
        for k, (n, places, years) in sorted(groups.items(), key=lambda x: -x[1][0])[:15]:
            yield {"source": "Europe PMC", "name": name, "orcid": k if re.fullmatch(r"[\dX-]{19}", k) else "", "papers": n, "orgs": [p for p, _ in places.most_common(3)],
                   "years": f"{min(filter(None, years), default='')}–{max(filter(None, years), default='')}", "note": f"前 {len(rows)} 篇里的统计，共命中 {total} 篇"}

    def rw():
        rows = [r for r in retraction_watch() if any(same_name(name, a) == "full" for a in r["Author"].split(";"))]
        for place, n in Counter(p.strip() for r in rows for p in r["Institution"].split(";") if p.strip()).most_common(8):
            if not org or has_org(place, org):
                yield {"source": "Retraction Watch", "name": name, "orgs": [place], "records": n, "note": "撤稿、更正或关注记录里的单位，合作者的单位也在内"}

    def arx():
        total, rows = arxiv_search(name, 100)
        if rows:
            yield {"source": "arXiv", "name": name, "papers": len(rows), "topics": [c for c, _ in Counter(r["arxiv_cat"] for r in rows).most_common(6)], "years": f"{min(r['year'] for r in rows)}–{max(r['year'] for r in rows)}",
                   "coauthors": [n for n, _ in Counter(x for r in rows for x in r["authors"] if not same_name(name, x)).most_common(8)], "note": f"arXiv 不标单位，这里只按姓名，可能混有同名的人；共命中 {total} 篇"}

    run_sources(out, {"OpenAlex": oa, "ORCID": orcid, "Europe PMC": pmc, "arXiv": arx, "Retraction Watch": rw})
    return out


def run_sources(out, jobs):
    with ThreadPoolExecutor(5) as pool:
        for name, f in [(n, pool.submit(lambda j=j: list(j()))) for n, j in jobs.items()]:
            try:
                out["candidates"] += f.result()
            except (OSError, ValueError, KeyError, ET.ParseError) as e:
                out["problems"].append(f"{name} 没查成：{e}")


def who_org(org):
    out = {"query": {"org": org}, "candidates": [], "problems": []}

    def ror():
        for i in (fetch("https://api.ror.org/v2/organizations?" + urllib.parse.urlencode({"query": org})) or {}).get("items", [])[:6]:
            names = sorted(i["names"], key=lambda n: ("ror_display" not in n["types"], n.get("lang") != "en"))
            place = ((i.get("locations") or [{}])[0].get("geonames_details") or {})
            yield {"source": "ROR", "ror": i["id"], "name": names[0]["value"], "aliases": [n["value"] for n in names[1:6]], "place": f"{place.get('name', '')}, {place.get('country_name', '')}"}
    run_sources(out, {"ROR": ror})
    return out


# ---------- 找论文 ----------

def gather(a):
    """返回（论文列表，来源说明，按单位估计的总数）。每篇的 match 说明凭什么算到这个人或机构名下。"""
    papers, sources, total = [], [], 0

    def add(name, fn):
        nonlocal total
        try:
            n, got = fn()
            sources.append({"name": name, "ok": True, "count": n})
            papers.extend(got)
            total = max(total, n)
        except (OSError, ValueError, KeyError, ET.ParseError) as e:
            sources.append({"name": name, "ok": False, "error": str(e)[:120]})
            log(f"{name} 没查成：{e}")

    years = f" AND PUB_YEAR:[{a.start or 1900} TO {a.end or 2100}]" if a.start or a.end else ""
    oa_years = f",publication_year:{a.start or 1900}-{a.end or 2100}" if a.start or a.end else ""
    if a.orcid:
        def epmc_orcid():
            n, r = epmc(f'AUTHORID:"{a.orcid}"{years}', 1000)
            return n, [from_epmc(x, "orcid") for x in r]
        add("ORCID", lambda: (len(w := orcid_works(a.orcid)), w))
        add("Europe PMC（ORCID）", epmc_orcid)
        add("arXiv（ORCID）", lambda: (len(w := [{**p, "match": "arxiv_orcid"} for p in arxiv_feed(arxiv_get(f"https://arxiv.org/a/{a.orcid}.atom2"))]), w))
    if a.name:
        def arxiv_name():
            _, rows = arxiv_search(a.name, 300)
            return len(rows), [{**p, "match": "arxiv_name"} for p in rows]
        add("arXiv（姓名）", arxiv_name)
    if a.openalex:
        add("OpenAlex", lambda: openalex_works(f"author.id:{a.openalex}{oa_years}", 1000, "openalex"))
    elif a.orcid:
        def oa_orcid():
            who = openalex(f"authors/orcid:{a.orcid}")
            return openalex_works(f"author.id:{who['id'].rsplit('/', 1)[-1]}{oa_years}", 1000, "openalex") if who else (0, [])
        add("OpenAlex", oa_orcid)
    if a.name and a.org:
        def by_name():
            _, rows = epmc(f'AUTH:"{a.name}" AND {aff(a.org)}{years}', 600, core=True)
            got = []
            for r in rows:
                for x in (r.get("authorList") or {}).get("author") or []:  # 名字和单位要落在同一位作者身上
                    how = same_name(a.name, f"{x.get('firstName') or x.get('initials') or ''} {x.get('lastName') or ''}")
                    affs = " ".join(y["affiliation"] for y in (x.get("authorAffiliationDetailsList") or {}).get("authorAffiliation") or [])
                    oid = (x.get("authorId") or {}).get("value")
                    if how and has_org(affs, a.org) and not (a.orcid and oid and oid != a.orcid):
                        got.append(from_epmc(r, "name_org" if how == "full" else "initial_org"))
                        break
            return len(got), got
        add("Europe PMC（姓名加单位）", by_name)
    if a.org and not a.name and not a.orcid and not a.openalex:
        def org_open():
            n, _ = epmc(f"{aff(a.org)}{years}", 1)
            _, r = epmc(f"{aff(a.org)} AND OPEN_ACCESS:y AND IN_EPMC:y{years} sort_date:y", a.max * 2)
            return n, [from_epmc(x, "org") for x in r]
        add("Europe PMC（单位）", org_open)
        if a.ror:
            add("OpenAlex", lambda: openalex_works(f"authorships.institutions.ror:{a.ror},open_access.is_oa:true{oa_years}", 200, "org", sort="publication_date:desc"))
            # arXiv 自己不能按单位搜，靠 OpenAlex 里 arXiv 这个来源的编号
            add("arXiv（经 OpenAlex）", lambda: openalex_works(f"authorships.institutions.ror:{a.ror},locations.source.id:S4306400194{oa_years}", 200, "org", sort="publication_date:desc"))
        else:
            sources.append({"name": "arXiv", "ok": False, "error": "按单位找 arXiv 论文需要 --ror"})

    # 撤稿库：按 DOI 或 PMID 对上已找到的；姓名和单位都对得上的，直接补进来；只有同名的，单独列出
    loose = []

    def rw():
        rows = retraction_watch()
        n = 0
        for r in rows:
            person = a.name and any(same_name(a.name, x) == "full" for x in r["Author"].split(";"))
            place = a.org and has_org(r["Institution"], a.org)
            if (a.name and person and place) or (not a.name and not a.orcid and not a.openalex and place):
                papers.append(rw_paper(r, "rw_name_org" if a.name else "rw_org"))
                n += 1
            elif person:
                loose.append({"title": r["Title"], "journal": r["Journal"], "doi": r["OriginalPaperDOI"], "institution": r["Institution"][:300], **rw_notice(r)})
        return n, []
    add("Retraction Watch", rw)
    return papers, sources, total, loose


def merge(papers, a):
    """同一篇只留一条：先按编号，再按题名（预印本和正式版合并）。"""
    by, out = {}, []
    for p in papers:
        p["arxiv"] = p.get("arxiv") or arxiv_id(p["doi"])
        if not p["title"] or NOT_PAPER.match(p["title"]) or (p["year"] and ((a.start and p["year"] < a.start) or (a.end and p["year"] > a.end))):
            continue
        t = norm(p["title"])
        keys = [k for k in (p["doi"] and "d" + p["doi"], p["pmid"] and "p" + str(p["pmid"]), p["pmcid"], p["arxiv"] and "a" + p["arxiv"], len(t) > 25 and "t" + t) if k]
        old = next((by[k] for k in keys if k in by), None)
        if old is None:
            old = {**p, "matches": [], "versions": []}
            out.append(old)
        elif old is not p:
            if p["doi"] and old["doi"] and p["doi"] != old["doi"]:
                if old["preprint"] and not p["preprint"]:  # 以正式版为准
                    old["versions"].append(old["doi"])
                    old.update({k: v for k, v in p.items() if v and k != "match"}, preprint=False)
                elif p["doi"] not in old["versions"]:
                    old["versions"].append(p["doi"])
            for k, v in p.items():
                if v and not old.get(k):
                    old[k] = v
        if p["match"] not in old["matches"]:
            old["matches"].append(p["match"])
        for k in keys:
            by[k] = old
    for p in out:
        p.pop("match")
    return out


def attach_arxiv(papers):
    """补上 arXiv 的备注：作者撤回，或管理员标注的文字重叠。"""
    need = {p["arxiv"]: p for p in papers if p["arxiv"] and "arxiv_note" not in p}
    try:
        for k, m in arxiv_by_id(list(need)).items():
            if k in need:
                need[k].update({x: m[x] for x in ("arxiv_note", "arxiv_v", "arxiv_cat")})
                need[k].setdefault("authors", m["authors"])
    except (OSError, ET.ParseError) as e:
        log(f"arXiv 备注没取全：{e}")
    for p in papers:
        if re.search(r"\b(this|the)\b.{0,40}\bwithdrawn\b|^withdrawn\b", p.get("arxiv_note") or "", re.I):
            p["notices"].append({"nature": "arXiv withdrawal", "date": "", "reasons": [p["arxiv_note"][:300]], "doi": ""})


def attach_notices(papers):
    dois, pmids = defaultdict(list), defaultdict(list)
    for r in retraction_watch():
        if (r["OriginalPaperDOI"] or "").startswith("10."):
            dois[clean_doi(r["OriginalPaperDOI"]).lower()].append(r)
        if (r["OriginalPaperPubMedID"] or "0") != "0":
            pmids[r["OriginalPaperPubMedID"]].append(r)
    for p in papers:
        rows = {r["Record ID"]: r for d in [p["doi"], *p["versions"]] for r in dois.get(d, [])} | {r["Record ID"]: r for r in pmids.get(str(p["pmid"]), [])}
        p["notices"] = sorted((rw_notice(r) for r in rows.values()), key=lambda n: n["date"])


def add_pmcids(papers):
    need = {p["doi"]: p for p in papers if p["doi"] and not p["pmcid"]}
    for i in range(0, len(need), 150):
        part = list(need)[i:i + 150]
        try:
            d = fetch("https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/?" + urllib.parse.urlencode({"ids": ",".join(part), "idtype": "doi", "format": "json", "tool": "paper-lie-detector"})) or {}
        except (OSError, ValueError) as e:
            log(f"编号转换没成功：{e}")
            return
        for r in d.get("records") or []:
            p = need.get((r.get("doi") or r.get("requested-id") or "").lower())
            if p is not None and r.get("pmcid"):
                p["pmcid"] = r["pmcid"]


# ---------- 下载 ----------

HOSTS, HOSTS_LOCK = {}, threading.Lock()


def download(url, path, limit=MAX_FILE):
    """下载到 path；超过 limit 就放弃。"""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    part = Path(f"{path}.part")
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=40) as r, part.open("wb") as f:
                n = 0
                while chunk := r.read(1 << 16):
                    n += len(chunk)
                    if n > limit:
                        raise ValueError("文件太大")
                    f.write(chunk)
            part.replace(path)
            return n
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == 2:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == 2:
                raise
        finally:
            part.unlink(missing_ok=True)
        time.sleep(2 * (attempt + 1))


def s3_files(pmcid):
    """列出这篇在 PMC 开放存储里的文件，只取最新一版。"""
    with urllib.request.urlopen(urllib.request.Request(f"{S3}/?list-type=2&prefix={pmcid}.", headers={"User-Agent": UA}), timeout=30) as r:
        x = r.read().decode("utf-8", "replace")
    got = [(html.unescape(k), int(s)) for k, s in re.findall(r"<Key>([^<]+)</Key>.*?<Size>(\d+)</Size>", x, re.S)]
    last = max((int(m[1]) for k, _ in got if (m := re.match(r"PMC\d+\.(\d+)/", k))), default=0)
    return {k.split("/", 1)[1]: (k, s) for k, s in got if k.startswith(f"{pmcid}.{last}/") and "/" not in k.split("/", 1)[1]}


def safe(name):
    return re.sub(r"[^\w.-]+", "_", unicodedata.normalize("NFKC", name))[-80:].lstrip(".") or "file"


def unzip(path, out, room):
    """只取表格，名字压平，限制大小和个数。"""
    n = 0
    with zipfile.ZipFile(path) as z:
        for i in z.infolist():
            if n >= room or not i.filename.lower().endswith(DATA) or i.file_size > MAX_FILE or "__MACOSX" in i.filename:
                continue
            (out / safe(f"{Path(path).stem}_{Path(i.filename).name}")).write_bytes(z.read(i))
            n += 1
    return n


def open_pdf(doi):
    """几家开放出版社的 PDF 地址有固定写法。付费文章会返回网页，不会当成 PDF 存下来。"""
    if m := re.match(r"10\.1371/journal\.(p\w+)\.", doi or ""):
        site = {"pone": "plosone", "pbio": "plosbiology", "pmed": "plosmedicine", "pgen": "plosgenetics", "ppat": "plospathogens", "pcbi": "ploscompbiol", "pntd": "plosntds"}.get(m[1])
        return site and f"https://journals.plos.org/{site}/article/file?id={doi}&type=printable"
    for head, url in (("10.3389/", "https://www.frontiersin.org/articles/{0}/pdf"), ("10.1038/", "https://www.nature.com/articles/{1}.pdf"), ("10.1186/", "https://link.springer.com/content/pdf/{0}.pdf")):
        if (doi or "").startswith(head):
            return url.format(doi, doi.split("/", 1)[1])
    return ""


def grab(p, folder):
    """下载一篇。返回这篇拿到了什么。"""
    got, figs = {"text": "", "images": 0, "data": 0, "notes": []}, {}
    folder.mkdir(parents=True, exist_ok=True)
    if p["pmcid"]:
        try:
            files = s3_files(p["pmcid"])
        except OSError as e:
            files = {}
            got["notes"].append(f"PMC 列表没取到：{e}")
        xml = next((v for k, v in files.items() if k.endswith(".xml")), None)
        if xml:
            url = lambda key: f"{S3}/{urllib.parse.quote(key)}"
            try:
                download(url(xml[0]), folder / "paper.xml")
                got["text"] = "xml"
                figs = parse_jats(folder / "paper.xml")["figures"]
            except (OSError, ValueError, ET.ParseError) as e:
                got["notes"].append(f"全文没取到：{e}")
                figs = {}
            best = {}
            for k, (key, size) in files.items():
                if k.lower().endswith(IMG) and size <= MAX_FILE and size > 4000 and (not figs or Path(k).stem in figs):
                    if Path(k).stem not in best or size > best[Path(k).stem][1]:
                        best[Path(k).stem] = (key, size, k)
            tables = [(key, size, k) for k, (key, size) in files.items() if k.lower().endswith(DATA + (".zip",)) and size <= MAX_FILE]
            if len(best) > MAX_IMAGES:
                got["notes"].append(f"图片太多，只取了前 {MAX_IMAGES} 张")
            for sub, items in (("img", sorted(best.values(), key=lambda x: x[2])[:MAX_IMAGES]), ("data", tables[:MAX_DATA])):
                (folder / sub).mkdir(exist_ok=True)
                for key, _, k in items:
                    f = folder / sub / safe(k)
                    try:
                        download(url(key), f)
                        if k.lower().endswith(".zip"):
                            unzip(f, folder / "data", MAX_DATA)
                            f.unlink()
                    except (OSError, ValueError, zipfile.BadZipFile, RuntimeError, NotImplementedError) as e:
                        got["notes"].append(f"{k} 没取到：{e}")
            got["images"] = len(list((folder / "img").iterdir()))
            got["data"] = len(list((folder / "data").iterdir()))
    if not got["text"] and p.get("arxiv"):
        early = folder.parent.parent / "arxiv" / f"{p['arxiv'].replace('/', '_')}.pdf"
        try:
            if early.exists():
                early.replace(folder / "paper.pdf")
            else:
                arxiv_pdf(p, folder / "paper.pdf")
            got["text"] = "arxiv"
        except (OSError, ValueError) as e:
            got["notes"].append(f"arXiv 的 PDF 没取到：{e}")
    link = p.get("pdf") or open_pdf(p["doi"]) if not got["text"] or (figs and not got["images"]) else ""
    if re.match(r"https?://", link or ""):  # 没有全文，或者有全文但没有图：找出版社的开放 PDF
        host = urllib.parse.urlsplit(link).hostname or ""
        with HOSTS_LOCK:
            gate = HOSTS.setdefault(host, threading.Lock())
        with gate:  # 同一个网站一次只下一篇，间隔几秒
            try:
                download(link, folder / "paper.pdf", 60 * MB)
                if (folder / "paper.pdf").read_bytes()[:1024].find(b"%PDF") < 0:
                    (folder / "paper.pdf").unlink()
                    raise ValueError("网站给的不是 PDF")
                got["text"] = got["text"] or "pdf"
            except (OSError, ValueError) as e:
                got["notes"].append(f"开放 PDF 没取到：{e}")
            time.sleep(3 if "arxiv" in host else 1)
    if not got["text"]:
        got["notes"].append("没有能直接下载的开放全文")
    return got


def cmd_fetch(a):
    out = Path(a.out)
    if (out / "papers.json").exists():
        sys.exit(f"{out} 里已有上一次的结果，换一个目录，或先删掉它")
    if not (a.orcid or a.openalex or a.org):
        sys.exit("只给名字会混进同名的人。请加 --org，或先用 who 找到 ORCID 或 OpenAlex 编号")
    raw, sources, total, loose = gather(a)
    papers = merge(raw, a)
    if not papers:
        sys.exit("没有找到论文。换一种写法（英文名、拼音、姓和名对调、机构的英文全名）再试")
    unsure = []
    if a.name:
        papers, unsure = confirm_arxiv(papers, a.org, out, 2 * a.max)
        if not papers:
            sys.exit(f"arXiv 上有 {len(unsure)} 篇同名的，但都确认不了是不是这个人。给 --orcid，或换一个 --org 再试")
    attach_notices(papers)
    add_pmcids(papers)
    attach_arxiv(papers)
    if a.org and not (a.name or a.orcid or a.openalex):  # 机构：有记录的最多占一半，其余取最近的开放论文
        noted = sorted((p for p in papers if p["notices"]), key=lambda p: p["notices"][-1]["date"], reverse=True)
        rest = sorted((p for p in papers if not p["notices"]), key=lambda p: (not (p["pmcid"] or p["arxiv"]), -(p["year"] or 0)))
        pick = noted[:max(a.max // 2, a.max - len(rest))]
        pick += rest[:a.max - len(pick)]
        rule = "org"
    else:
        noted = [p for p in papers if p["notices"]]
        pick = sorted(papers, key=lambda p: (not p["notices"], not (p["pmcid"] or p["arxiv"] or p.get("pdf")), -(p["year"] or 0)))[:a.max]
        rule = "person"
    pick.sort(key=lambda p: (-(p["year"] or 0), p["title"]))
    for i, p in enumerate(pick, 1):
        p["id"] = f"p{i:0{max(2, len(str(len(pick))))}d}"
    log(f"找到 {len(papers)} 篇，这次取 {len(pick)} 篇，开始下载…")
    with ThreadPoolExecutor(8) as pool:
        for n, (p, got) in enumerate(zip(pick, pool.map(lambda p: grab(p, out / "papers" / p["id"]), pick)), 1):
            p["got"] = got
            if n % 10 == 0 or n == len(pick):
                log(f"  {n}/{len(pick)}")
    meta = {"subject": {"kind": "org" if rule == "org" else "person", "name": a.title or a.name or a.org or a.orcid or a.openalex, "org": a.org or "", "orcid": a.orcid or "", "openalex": a.openalex or "", "ror": a.ror or ""},
            "date": date.today().isoformat(), "found": len(papers), "total_estimate": max(total, len(papers)), "with_notices": len(noted), "rule": rule, "max": a.max, "years": [a.start, a.end],
            "sources": sources, "same_name_records": loose[:50], "same_name_total": len(loose),
            "arxiv_unconfirmed": [{"title": p["title"], "arxiv": p["arxiv"], "year": p["year"]} for p in unsure[:50]], "arxiv_unconfirmed_total": len(unsure), "papers": pick}
    for f in (out / "arxiv").glob("*.pdf") if (out / "arxiv").exists() else []:
        f.unlink()  # 没有选中的，不留
    (out / "papers.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"found": len(papers), "selected": len(pick), "full_text": sum(bool(p["got"]["text"]) for p in pick), "images": sum(p["got"]["images"] for p in pick),
                      "data_files": sum(p["got"]["data"] for p in pick), "with_notices": len(noted), "same_name_only": len(loose), "arxiv_unconfirmed": len(unsure), "sources": sources,
                      "next": f"batch.py check {out}"}, ensure_ascii=False, indent=2))


# ---------- 读全文 ----------

def strip_ns(root):
    for e in root.iter():
        if isinstance(e.tag, str) and "}" in e.tag:
            e.tag = e.tag.split("}", 1)[1]
    return root


def words(e):
    return re.sub(r"\s+", " ", "".join(e.itertext())).strip() if e is not None else ""


def grid(table):
    """把 JATS 表格摊平成二维数组，合并单元格重复填。"""
    rows, hold = [], {}
    for i, tr in enumerate(table.iter("tr")):
        row, j = {}, 0
        for c in tr:
            if c.tag not in ("td", "th"):
                continue
            while hold.get((i, j)) is not None:
                j += 1
            text = words(c)
            try:
                w, h = min(60, int(c.get("colspan") or 1)), min(300, int(c.get("rowspan") or 1))
            except ValueError:
                w = h = 1
            for y in range(h):
                for x in range(w):
                    hold[i + y, j + x] = text
            j += w
        row = {x: t for (y, x), t in hold.items() if y == i}
        rows.append([row.get(x, "") for x in range(max(row, default=-1) + 1)])
    return rows


def parse_jats(path):
    root = strip_ns(ET.parse(path).getroot())
    figs = {}
    for f in root.iter("fig"):
        cap = {"label": words(f.find("label")), "caption": words(f.find("caption"))[:1500]}
        for g in f.iter("graphic"):
            href = next((v for k, v in g.attrib.items() if k.endswith("href")), "")
            if href:
                figs[Path(href).stem if href.lower().endswith(IMG) else href] = cap
    tables = [{"label": words(t.find("label")) or f"Table {i}", "caption": words(t.find("caption"))[:400], "rows": grid(x)}
              for i, t in enumerate(root.iter("table-wrap"), 1) for x in t.iter("table")]
    refs = []
    for r in root.iter("ref"):
        doi = next((words(x) for x in r.iter("pub-id") if x.get("pub-id-type") == "doi"), "")
        text = words(r)
        if doi or arxiv_id(text):
            refs.append({"id": words(r.find("label")).strip(".") or r.get("id", ""), "doi": clean_doi(doi).lower(), "text": text[:500]})
    body = [words(p) for part in ("abstract", "body") for b in root.iter(part) for p in b.iter("p")]
    return {"text": "\n".join(body), "figures": figs, "tables": tables, "refs": refs}


# ---------- 单篇检查 ----------

N_IN_HEAD = re.compile(r"\bn\s*=\s*([\d,]+)", re.I)
COUNT_PCT = re.compile(r"\s*(\d[\d,]*)\s*[(（\[]\s*(\d+(?:\.\d+)?)\s*%?\s*[)）\]]\s*")


def table_percents(t):
    """表头写着 n=… 的列，核对每个“人数（百分比）”。整列大多对得上时，才把少数对不上的当线索。"""
    out = []
    for j in range(max(map(len, t["rows"]), default=0)):
        col = [r[j] if j < len(r) else "" for r in t["rows"]]
        ns = {int(m[1].replace(",", "")) for c in col[:4] for m in N_IN_HEAD.finditer(c)}
        cells = [(i, m) for i, c in enumerate(col) if (m := COUNT_PCT.fullmatch(c))]
        if len(ns) != 1 or len(cells) < 6 or not (n := ns.pop()):
            continue
        bad = []
        for i, m in cells:
            k, pct = int(m[1].replace(",", "")), m[2]
            if k > n or abs(100 * k / n - float(pct)) > 0.6 * 10 ** -len(pct.partition(".")[2]):
                bad.append((i, k, pct))
        if bad and len(bad) <= max(1, 0.15 * len(cells)):
            for i, k, pct in bad[:5]:
                out.append({"kind": "number", "type": "percent", "where": f"{t['label']}，{t['rows'][i][0] or f'第 {i + 1} 行'}", "detail": f"{k}/{n} 应为 {100 * k / n:.2f}%，表中写 {pct}%",
                            "innocent": ["这一行的分母不是全组（有缺失值）", "抄录或四舍五入错误"]})
    return out


def text_leads(text):
    out, low = [], re.sub(r"\s+", " ", text.lower())
    for r in cs.check_text(text):
        if r["status"] == "inconsistent":
            out.append({"kind": "number", "type": "p_value", "where": r["loc"], "detail": r["detail"] + ("，显著与否的结论会变" if r.get("decision_flip") else ""),
                        "strong": bool(r.get("decision_flip")), "innocent": [s["error"] for s in r.get("honest_errors") or []] or ["抄录或四舍五入错误", "用了校正或单侧检验，但没写明"]})
    hits = [(w, ok) for w, ok in TORTURED.items() if w in low]
    if hits:
        out.append({"kind": "text", "type": "tortured_phrase", "where": "正文", "strong": len(hits) > 1, "detail": "；".join(f"“{w}”，通常写作 {ok}" for w, ok in hits),
                    "innocent": ["作者不熟悉英文术语，用了翻译软件"]})
    for w in AI_LEFT:
        if w in low:
            i = low.index(w)
            out.append({"kind": "text", "type": "ai_leftover", "where": "正文", "detail": f"留有 AI 回复的原话：“…{low[max(0, i - 60):i + 100]}…”", "strong": True,
                        "innocent": ["论文本身在研究 AI，这里是引用", "用 AI 润色后忘了删，且已声明"]})
            break
    return out


PDF_LOCK = threading.Lock()  # pdfium 不支持多线程


def pdf_text(path, pages=None):
    import pypdfium2 as pdfium
    with PDF_LOCK:
        pdf = pdfium.PdfDocument(path)
        return "\n".join(pdf[i].get_textpage().get_text_range() for i in range(min(len(pdf), pages or 400)))


def pdf_refs(text):
    """从 PDF 文字里取参考文献的 DOI 和 arXiv 编号，连同前后的文字。"""
    at = max((m.start() for m in re.finditer(r"^\W*(references|bibliography|参考文献)\W*$", text, re.I | re.M)), default=None)
    if at is None:
        return []
    tail, out = re.sub(r"[ \t\r\n\ufffe\xad]+", " ", text[at:]), []
    for m in re.finditer(r"\b10\.\d{4,}/[^\s,;\]]+|arxiv(?:\.org/(?:abs|pdf)/|[:\s.]+)" + ARXIV_ID, tail, re.I):
        near = tail[max(0, m.start() - 420):m.end() + 160]
        out.append({"id": "", "doi": clean_doi(m[0]).lower() if m[0].startswith("10.") else "", "text": near, "arxiv": (m[1] or "").lower()})
    return out


def wrong_refs(papers, refs):
    """引用里的 arXiv 编号，成批对回 arXiv 的题名和作者。题名、作者都对不上的才列出。"""
    want = defaultdict(list)
    for p in papers:
        for r in refs[p["id"]]:
            i = r.get("arxiv") or arxiv_id(r["text"])
            if i and i != p["arxiv"]:
                want[i].append((p["id"], r))
    log(f"核对 {len(want)} 个引用的 arXiv 编号…")
    ids = sorted(want)[:2000]
    known, out = arxiv_by_id(ids), defaultdict(list)
    for i in ids:
        for pid, r in want[i]:
            m, near = known.get(i), r["text"].lower()
            if m:
                big = [w for w in tokens(m["title"]) if len(w) > 3]
                have = set(tokens(near))
                if norm(m["title"]) in norm(near) or not big or sum(w in have for w in big) >= 0.5 * len(big) or any(tokens(n)[-1:] and tokens(n)[-1] in have for n in m["authors"][:4]):
                    continue
            out[pid].append((i, m, r))
    return {pid: {"kind": "ref", "type": "ref_mismatch", "where": f"参考文献 {len(rs)} 条", "strong": len(rs) > 1,
                  "detail": "；".join(f"arXiv:{i} " + (f"实际是《{m['title'][:90]}》（{m['authors'][0] if m['authors'] else ''}），和引用的文字对不上" if m else "在 arXiv 上查不到") for i, m, _ in rs[:6]),
                  "cited": [r["text"][-420:] for *_, r in rs[:6]], "innocent": ["编号抄错一位", "引用的论文后来改过题名", "程序从 PDF 取文字时串了行"]} for pid, rs in out.items()}, len(ids)


def data_leads(files):
    """在单独的进程里查，表太大时到点就停。"""
    if not files:
        return [], []
    try:
        r = subprocess.run([sys.executable, str(HERE / "check_data.py"), "--top", "12", *map(str, files)], capture_output=True, text=True, timeout=75, encoding="utf-8")
        d = json.loads(r.stdout)
    except subprocess.TimeoutExpired:
        if len(files) > 1:  # 逐个再试，能查多少查多少
            got = [data_leads([f]) for f in files]
            return [x for g, _ in got for x in g], [n for _, g in got for n in g]
        return [], [f"{files[0].name} 太大，没查完"]
    except ValueError:
        if len(files) > 1:
            got = [data_leads([f]) for f in files]
            return [x for g, _ in got for x in g], [n for _, g in got for n in g]
        return [], [f"{files[0].name} 读不出来"]
    return [{"kind": "data", "strong": f["type"] in FABRICATED, **f} for f in d["findings"]], []


def check_paper(p, folder, retracted):
    leads, notes, tables, figs, refs, text = [], [], [], {}, [], ""
    if (folder / "paper.xml").exists():
        try:
            d = parse_jats(folder / "paper.xml")
            text, tables, figs, refs = d["text"], d["tables"], d["figures"], d["refs"]
        except ET.ParseError as e:
            notes.append(f"全文解析失败：{e}")
    elif (folder / "paper.pdf").exists():
        try:
            text = pdf_text(folder / "paper.pdf")
            refs = pdf_refs(text)
        except Exception as e:  # pdfium 对坏文件抛出的类型不固定
            notes.append(f"PDF 读不出文字：{e}")
    leads += text_leads(text)
    m = re.search(r"(?:arXiv admin note: )?(?:substantial )?text overlap with[^.]*(?:\.\d+[^.]*)*", p.get("arxiv_note") or "", re.I)
    if m:
        leads.append({"kind": "text", "type": "arxiv_overlap", "where": "arXiv 管理员备注", "detail": m[0][:400], "strong": True,
                      "innocent": ["和自己的会议版、扩展版或学位论文重叠", "方法或背景段落沿用了自己以前的写法"]})
    for t in tables:
        leads += table_percents(t)
    bad = list({r["doi"]: r for r in refs if r["doi"] in retracted}.values())
    if bad:
        names = "；".join(f"[{r['id']}] {r['text'][:110]}（{retracted[r['doi']]} 撤稿）" for r in bad[:6])
        leads.append({"kind": "ref", "type": "cites_retracted", "where": f"参考文献 {len(bad)} 条", "detail": names, "innocent": ["引用时还没有撤稿", "引用它正是为了讨论撤稿"]})
    got, more = data_leads(sorted((folder / "data").glob("*")) if (folder / "data").exists() else [])
    return leads + got, notes + more, tables, figs, refs, {"characters": len(text), "tables": len(tables), "refs_checked": len({r["doi"] or r["text"][:80] for r in refs})}


# ---------- 图片 ----------

def flip_desc(d):
    """左右翻转之后的 SIFT 描述子，不用把图翻过来重算。"""
    o = [(8 - k) % 8 for k in range(8)]
    return d.reshape(-1, 4, 4, 8)[:, ::-1][..., o].reshape(-1, 128)


@lru_cache(maxsize=12)
def loaded(path):
    import cv2
    import find_duplicates as fd
    im = fd.load(path)
    if im is None or min(im["bgr"].shape[:2]) / im["scale"] < 140 or max(im["bgr"].shape[:2]) > 6 * min(im["bgr"].shape[:2]):  # 徽标、页眉字条
        return None

    def photo_only(gray):
        pts, desc = fd.features(gray)
        if desc is None:
            return pts, desc
        at = pts.round().astype(int)
        keep = fd.photo_mask(gray)[at[:, 1].clip(0, gray.shape[0] - 1), at[:, 0].clip(0, gray.shape[1] - 1)] > 0
        return pts[keep], desc[keep]
    return im, photo_only(im["gray"]), photo_only(cv2.flip(im["gray"], 1))


def one_image(path):
    """取特征，并在图内找重复。"""
    import cv2
    import numpy as np
    import find_duplicates as fd
    cv2.setNumThreads(1)
    try:
        got = loaded(path)
    except cv2.error:
        got = None
    if not got:
        return None
    im, f, ff = got
    if f[1] is None or not len(f[1]):
        return {"desc": np.zeros((0, 128), np.uint8), "pts": np.zeros((0, 2), np.float32), "recs": []}
    keep = np.random.default_rng(0).permutation(len(f[1]))[:3000]
    return {"desc": f[1][keep].astype(np.uint8), "pts": f[0][keep], "recs": same_photo(im, fd.compare(im, im, f, f, ff))}


def same_photo(im, recs):
    """只留照片内容一致的，每对图最多三处。"""
    import find_duplicates as fd
    recs = [r for r in recs if r["texture"] >= MIN_TEXTURE and not fd.looks_like_chart(im, r["box_a"])]
    return sorted(recs, key=lambda r: -r["matched_points"])[:3]


def two_images(pair):
    import cv2
    import find_duplicates as fd
    cv2.setNumThreads(1)
    A, B = loaded(pair[0]), loaded(pair[1])
    return same_photo(A[0], fd.compare(A[0], B[0], A[1], B[1], B[2]))


def candidates(got, limit):
    """从所有图里挑出可能相似的图对：每个特征点在全部图里找最近的几个，匹配点的相对位置也要一致。"""
    import cv2
    import numpy as np
    owner = np.repeat(np.arange(len(got)), [len(g["desc"]) for g in got])
    if len(got) < 2 or len(owner) < 50:
        return [], 0
    D, P = np.vstack([g["desc"] for g in got]).astype(np.float32), np.vstack([g["pts"] for g in got])
    sample = D[np.random.default_rng(0).permutation(len(D))[:40000]]
    mean = sample.mean(0)
    axes = np.linalg.eigh(np.cov((sample - mean).T))[1][:, -40:].astype(np.float32)
    index = cv2.flann_Index((D - mean) @ axes, {"algorithm": 1, "trees": 4})
    score = Counter()
    for flipped in (False, True):
        q = ((flip_desc(D) if flipped else D) - mean) @ axes

        def look(c):
            idx, dist = index.knnSearch(np.ascontiguousarray(q[c]), 6, params={"checks": 48})
            good = (owner[idx] != owner[c][:, None]) & (dist < 0.6 * dist[:, -1:] + 1e-6)
            r, k = np.nonzero(good)
            return np.stack([c[r], idx[r, k]], 1)
        with ThreadPoolExecutor(WORKERS) as pool:
            hits = np.vstack(list(pool.map(look, np.array_split(np.arange(len(q)), max(1, len(q) // 8000)))))
        o = owner[hits]
        hits = hits[np.lexsort((o[:, 1], o[:, 0]))]
        key = owner[hits[:, 0]].astype(np.int64) * len(got) + owner[hits[:, 1]]
        for part in np.split(hits, np.flatnonzero(np.diff(key)) + 1):
            if len(part) < 5:
                continue
            src, dst = P[part[:, 0]].copy(), P[part[:, 1]]
            if flipped:
                src[:, 0] *= -1
            M, inl = cv2.estimateAffinePartial2D(src, dst, method=cv2.RANSAC, ransacReprojThreshold=6, maxIters=500)
            if M is not None and inl.sum() >= 5 and 0.15 < np.hypot(M[0, 0], M[1, 0]) < 7:
                x, y = sorted((int(owner[part[0, 0]]), int(owner[part[0, 1]])))
                score[x, y] = max(score[x, y], int(inl.sum()))
    ranked = [k for k, _ in score.most_common()]
    return ranked[:limit], len(ranked)


def draw(a, b, rec, path):
    import cv2
    import find_duplicates as fd
    fd.draw(loaded(a)[0], loaded(b)[0], rec, path.with_suffix(".png"))
    im = cv2.imread(str(path.with_suffix(".png")))
    path.with_suffix(".png").unlink()
    s = min(1, 1500 / im.shape[1])
    cv2.imwrite(str(path), cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 84])


def image_leads(out, papers, figs):
    """返回（各篇内部的线索，跨论文线索，统计）。"""
    import find_duplicates as fd
    files = []
    for p in papers:
        d = out / "papers" / p["id"]
        if (d / "paper.pdf").exists() and not any((d / "img").glob("*")):
            (d / "img").mkdir(exist_ok=True)
            try:
                fd.from_pdf(str(d / "paper.pdf"), d / "img", [])
            except Exception as e:  # 同上，坏 PDF
                p["got"]["notes"].append(f"PDF 图片没导出：{e}")
            for f in sorted((d / "img").iterdir())[MAX_IMAGES:]:
                f.unlink()
            p["got"]["images"] = len(list((d / "img").iterdir()))
        files += [(p, str(f)) for f in sorted((d / "img").glob("*"))] if (d / "img").exists() else []
    stats = {"images": len(files), "pairs_checked": 0, "pairs_skipped": 0}
    inside, cross = defaultdict(list), []
    if not files:
        return inside, cross, stats
    log(f"比对 {len(files)} 张图片…")
    (out / "evidence").mkdir(exist_ok=True)

    def label(p, path):
        cap = figs[p["id"]].get(Path(path).stem) or next((v for k, v in figs[p["id"]].items() if safe(k) == Path(path).stem), {})
        page = re.search(r"_p(\d+)_img(\d+)$", Path(path).stem)
        return cap.get("label") or (f"第 {page[1]} 页图 {page[2]}" if page else Path(path).name), cap.get("caption", "")

    def hue(path, p, q):
        """两处红绿蓝比例的差别，0 是一样，1 是完全不同。"""
        im, s = loaded(path)[0]["bgr"].astype(float), loaded(path)[0]["scale"]
        v = [im[int(y0 * s):int(y1 * s) + 1, int(x0 * s):int(x1 * s) + 1].reshape(-1, 3).mean(0) for x0, y0, x1, y1 in (p, q)]
        return float(abs(v[0] / (v[0].sum() + 1) - v[1] / (v[1].sum() + 1)).sum())

    def colour(path, p):
        im, s = loaded(path)[0]["bgr"].astype(float), loaded(path)[0]["scale"]
        v = im[int(p[1] * s):int(p[3] * s) + 1, int(p[0] * s):int(p[2] * s) + 1].reshape(-1, 3).mean(0)
        return float((v.max() - v.min()) / (v.max() + 1))

    def side_by_side(path, r):
        """同一张图里，彩色照片原样平移到同一行或同一列。"""
        t, (x0, y0, x1, y1) = r["transform"], r["box_a"]
        if t["flipped"] or abs(t["rotation"]) > 2 or abs(t["scale"] - 1) > 0.05 or min(abs(r["box_a"][k] - r["box_b"][k]) for k in (0, 1)) >= 12:
            return False
        im, s = loaded(path)[0]["bgr"].astype(float), loaded(path)[0]["scale"]
        v = im[int(y0 * s):int(y1 * s) + 1, int(x0 * s):int(x1 * s) + 1]
        return float((v.max(2) - v.min(2)).mean()) > 12  # 灰度的胶图和电镜图不算

    def lead(pa, a, pb, b, r):
        t = r["transform"]
        how = [w for w in ("左右翻转" if t["flipped"] else "", f"旋转 {t['rotation']}°" if abs(t["rotation"]) > 2 else "", f"缩放 {t['scale']} 倍" if abs(t["scale"] - 1) > 0.05 else "",
                           "调过对比度" if not 0.8 < t["contrast"] < 1.25 else "") if w]
        (la, ca), (lb, cb) = label(pa, a), label(pb, b)
        same_file = a == b
        hint = ""
        if pa is pb and not 0.6 < t["scale"] < 1.67:
            hint = "多半是局部放大图，看图注有没有写明"
        elif same_file and hue(a, r["box_a"], r["box_b"]) > 0.35:
            hint = "两处颜色不同，多半是同一视野的单通道和合成图，看标签"
        elif same_file and not t["flipped"] and min(abs(r["box_a"][k] - r["box_b"][k]) for k in (0, 1)) < 12 and colour(a, r["box_a"]) > 0.25:
            hint = "同一行或同一列的彩色面板，可能是同一视野的不同通道，看标签"
        rec = {"kind": "image", "type": "image_reuse", "where": f"{la} 内部两处" if same_file else f"{la} 与 {lb}" if pa is pb else f"{pa['id']} 的 {la} 与 {pb['id']} 的 {lb}",
               "detail": f"两处区域对齐后，照片纹理的相关性为 {r['texture']}，{r['matched_points']} 个特征点位置一致" + (f"；要经过{'、'.join(how)}才能重合" if how else "；没有翻转或缩放"),
               "transform": t, "strong": not hint, **({"hint": hint} if hint else {}), "size": r["matched_points"], "captions": [ca, cb][:1 if same_file else 2], "files": sorted({a, b}),
               "innocent": ["图注写明了是同一样本或放大图", "连续切片、合成通道或同一视野的不同通道", "排版时贴错了文件"]}
        name = f"{pa['id']}-{pb['id']}-{sum(map(len, inside.values())) + len(cross) + 1}.jpg"
        draw(a, b, r, out / "evidence" / name)
        rec["view"] = f"evidence/{name}"
        rec["_row"] = same_file and side_by_side(a, r)
        if pa is pb:
            inside[pa["id"]].append(rec)
        else:
            cross.append({"papers": [pa["id"], pb["id"]], **rec})

    with ProcessPoolExecutor(WORKERS) as pool:
        got = list(pool.map(one_image, [f for _, f in files], chunksize=2))
        for (p, f), g in zip(files, got):
            if g is None:
                p["got"]["notes"].append(f"{Path(f).name} 读不出来")
                continue
            for r in g["recs"]:
                lead(p, f, p, f, r)
        ok = [i for i, g in enumerate(got) if g is not None]
        pairs, wanted = candidates([got[i] for i in ok], 1200)
        stats.update(pairs_checked=len(pairs), pairs_skipped=wanted - len(pairs))
        pairs = [(ok[x], ok[y]) for x, y in pairs]
        for (x, y), recs in zip(pairs, pool.map(two_images, [(files[x][1], files[y][1]) for x, y in pairs], chunksize=4)):
            for r in recs:
                lead(files[x][0], files[x][1], files[y][0], files[y][1], r)
    for pid, recs in inside.items():
        inside[pid] = merge_rows(recs)
    for c in cross:
        c.pop("_row")
    return inside, cross, stats


def merge_rows(recs):
    """一篇里有三张以上的图都是并排的相同画面，那是排版方式（处理前后、连续帧），合成一条，免得淹没别的线索。"""
    row = [r for r in recs if r.pop("_row")]
    files = sorted({r["files"][0] for r in row})
    if len(files) < 3:
        return recs
    top = max(row, key=lambda r: r["size"])
    names = list(dict.fromkeys(r["where"].removesuffix(" 内部两处") for r in sorted(row, key=lambda r: -r["size"])))
    return [r for r in recs if not any(r is x for x in row)] + [{
        **top, "where": f"{len(files)} 张图，各自内部", "strong": False, "files": files, "captions": top["captions"],
        "detail": f"这些图里都有并排的相同画面，没有翻转或缩放：{'、'.join(names[:12])}{'等' if len(names) > 12 else ''}。下面是其中一张",
        "hint": "多半是同一张图处理前后的对比、连续帧或不同通道，看图注；标成不同样本的要单独列出"}]


# ---------- 跨论文的数字 ----------

def cross_tables(papers, tables):
    """不同论文的表格里，有没有整段一样的数字。“均值 (SD)”这样的格子拆成两列再比。"""
    bs = []
    for p in papers:
        for t in tables[p["id"]]:
            width = max(map(len, t["rows"]), default=0)
            rows = []
            for r in t["rows"]:
                line = []
                for c in (r + [""] * width)[:width]:
                    nums = re.findall(r"-?\d+(?:\.\d+)?", c.replace("−", "-").replace(",", "")) if re.fullmatch(r"[\s\d.,()（）\[\]±%−–<>*†‡§¶-]+", c or "x") else []
                    line += (nums + ["", ""])[:2] if len(nums) in (1, 2) else [c, ""]
                rows.append(line)
            bs += cd.blocks(f"{p['id']} {t['label']}", rows)
    owner = lambda w: w.split(" ", 1)[0]
    out = []
    for f in cd.repeated_runs(bs[:3000]):
        a, b = f["where"].split(" 与 ")[:2]
        if owner(a) != owner(b):
            f.pop("_rank", None)
            out.append({"papers": [owner(a), owner(b)], "kind": "data", "strong": True, **f, "innocent": ["两篇用的是同一批人或同一份数据，并且写明了", "引用了同一份参考值或标准表", "同一结果在两篇里重复发表"]})
    return out[:20]


def cmd_check(a):
    out = Path(a.out)
    meta = json.loads((out / "papers.json").read_text(encoding="utf-8"))
    papers = meta["papers"]
    try:
        retracted = {clean_doi(r["OriginalPaperDOI"]).lower(): rw_notice(r)["date"] for r in retraction_watch() if r["RetractionNature"] == "Retraction" and (r["OriginalPaperDOI"] or "").startswith("10.")}
    except OSError as e:
        retracted = {}
        meta["sources"].append({"name": "Retraction Watch（参考文献）", "ok": False, "error": str(e)[:120]})
    log(f"逐篇检查 {len(papers)} 篇…")
    tables, figs, refs, leads = {}, {}, {}, {}
    with ThreadPoolExecutor(WORKERS) as pool:
        for p, (found, notes, t, f, r, seen) in zip(papers, pool.map(lambda p: check_paper(p, out / "papers" / p["id"], retracted), papers)):
            p["got"]["notes"] += notes
            p["got"].update(seen)
            leads[p["id"]], tables[p["id"]], figs[p["id"]], refs[p["id"]] = found, t, f, r
    ref_ids = 0
    try:
        wrong, ref_ids = wrong_refs(papers, refs)
        for pid, r in wrong.items():
            leads[pid].append(r)
    except (OSError, ET.ParseError) as e:
        meta["sources"].append({"name": "arXiv（核对引用）", "ok": False, "error": str(e)[:120]})
    inside, cross, stats = image_leads(out, papers, figs)
    cross = cross_tables(papers, tables) + sorted(cross, key=lambda c: (not c["strong"], -c["size"]))[:60]
    for i, c in enumerate(cross, 1):
        c["id"] = f"x{i}"
    for p in papers:
        found = sorted(inside[p["id"]], key=lambda r: (not r["strong"], -r["size"]))[:15] + leads[p["id"]]
        found.sort(key=lambda r: (r["type"] not in FABRICATED, not r.get("strong")))  # 数据伪造的线索在最前
        for i, r in enumerate(found, 1):
            r["id"] = f"{p['id']}-{i}"
        p["leads"] = found
    scan = {**meta, "cross": cross, "image_stats": stats, "arxiv_refs_checked": ref_ids}
    (out / "scan.json").write_text(json.dumps(scan, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"papers": len(papers), "with_full_text": sum(bool(p["got"]["text"]) for p in papers), **stats, "arxiv_refs_checked": ref_ids, "leads": sum(len(p["leads"]) for p in papers), "cross_paper_leads": len(cross),
                      "by_type": dict(Counter(r["type"] for p in papers for r in p["leads"])), "papers_to_review": [p["id"] for p in papers if p["leads"]], "next": "逐条复核 scan.json 里的线索，写 review.json"}, ensure_ascii=False, indent=2))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("who")
    w.add_argument("name", nargs="?")
    w.add_argument("--org")
    f = sub.add_parser("fetch")
    f.add_argument("out")
    for k in ("--name", "--org", "--orcid", "--openalex", "--ror"):
        f.add_argument(k)
    f.add_argument("--title", help="报告里显示的名字，默认用 --name 或 --org")
    f.add_argument("--max", type=int, default=60, help="最多取多少篇（默认 60）")
    f.add_argument("--from", dest="start", type=int)
    f.add_argument("--to", dest="end", type=int)
    sub.add_parser("check").add_argument("out")
    a = ap.parse_args(argv)
    if a.cmd == "who":
        if not (a.name or a.org):
            ap.error("给一个名字，或用 --org 给一个机构")
        print(json.dumps(who_person(a.name, a.org) if a.name else who_org(a.org), ensure_ascii=False, indent=2))
    elif a.cmd == "fetch":
        a.orcid = re.sub(r"^https?://orcid\.org/", "", a.orcid or "") or None
        a.openalex = (a.openalex or "").rsplit("/", 1)[-1] or None
        cmd_fetch(a)
    else:
        cmd_check(a)


if __name__ == "__main__":
    main()
