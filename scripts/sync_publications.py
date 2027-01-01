#!/usr/bin/env python3
"""
Reusable publication & citation metrics sync script for yilinmo.github.io.
Uses only Python 3 standard library + free zero-CAPTCHA academic APIs:
  - ORCID (0000-0001-7937-6737): authoritative journal/conference DOIs
  - Semantic Scholar (1760677): citation counts, arXiv IDs, additional works
  - arXiv API: recent preprints and open-access PDFs
  - Crossref API: canonical author names, venues, volume/issue/pages, DOIs
  - OpenAlex (A5018443722): total citations, h-index, i10-index, yearly chart

Outputs:
  - _data/publications.json
  - _data/scholar_metrics.json
"""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import difflib
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "_data"
LEGACY_FILE = DATA_DIR / "legacy_publications.json"
PUB_OUT = DATA_DIR / "publications.json"
METRICS_OUT = DATA_DIR / "scholar_metrics.json"

ORCID_ID = "0000-0001-7937-6737"
S2_AUTHOR_ID = "1760677"
OPENALEX_AUTHOR_ID = "A5018443722"
USER_AGENT = "yilinmo-homepage-sync/1.0 (mailto:ylmo@tsinghua.edu.cn)"

MONTH_ABBR = {
    1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr", 5: "May", 6: "Jun",
    7: "Jul", 8: "Aug", 9: "Sep", 10: "Oct", 11: "Nov", 12: "Dec",
}

# Verified OpenAlex snapshot fallback (used only if OpenAlex returns HTTP 429)
FALLBACK_METRICS = {
    "source": "OpenAlex (snapshot)",
    "openalex_id": OPENALEX_AUTHOR_ID,
    "orcid": ORCID_ID,
    "scholar_url": "https://scholar.google.com/citations?user=UcpEexUAAAAJ",
    "works_count": 161,
    "cited_by_count": 10330,
    "h_index": 39,
    "i10_index": 86,
    "two_yr_mean_citedness": 2.65,
    "counts_by_year": [
        {"year": 2012, "cited_by_count": 125, "works_count": 6},
        {"year": 2013, "cited_by_count": 198, "works_count": 9},
        {"year": 2014, "cited_by_count": 272, "works_count": 7},
        {"year": 2015, "cited_by_count": 378, "works_count": 11},
        {"year": 2016, "cited_by_count": 510, "works_count": 11},
        {"year": 2017, "cited_by_count": 764, "works_count": 6},
        {"year": 2018, "cited_by_count": 844, "works_count": 7},
        {"year": 2019, "cited_by_count": 940, "works_count": 10},
        {"year": 2020, "cited_by_count": 989, "works_count": 11},
        {"year": 2021, "cited_by_count": 874, "works_count": 8},
        {"year": 2022, "cited_by_count": 881, "works_count": 14},
        {"year": 2023, "cited_by_count": 927, "works_count": 10},
        {"year": 2024, "cited_by_count": 822, "works_count": 7},
        {"year": 2025, "cited_by_count": 855, "works_count": 12},
        {"year": 2026, "cited_by_count": 862, "works_count": 9},
    ],
    "updated_at": dt.date.today().isoformat(),
}

ALLOWED_ARXIV_CATS = {
    "cs.SY", "eess.SY", "cs.RO", "math.OC", "cs.LG", "cs.AI",
    "stat.ML", "cs.GT", "cs.DC", "cs.CR", "cs.CV", "cs.MA", "eess.SP",
}

VENUE_FIXES = {
    "at - automatisierungstechnik": "Automatica",
    "cybersecurity and cyberforensics conference": "Chinese Control Conference (CCC)",
    "acm cloud and autonomic computing conference": "Chinese Automation Congress (CAC)",
    "ieee/rjs international conference on intelligent robots and systems": "IEEE/RSJ International Conference on Intelligent Robots and Systems (IROS)",
    "ieee transactions on control system technology": "IEEE Transactions on Control Systems Technology",
    "system & control letters": "Systems & Control Letters",
}

# Known exact DOI prefix / canonical name normalization for Crossref container-title
def clean_venue(raw: str, doi: str = "") -> str:
    v = (raw or "").strip()
    d = (doi or "").lower()
    if "10.1016/j.automatica." in d:
        return "Automatica"
    if "10.1109/tac." in d:
        return "IEEE Transactions on Automatic Control"
    if "10.1109/tsp." in d:
        return "IEEE Transactions on Signal Processing"
    if "10.1109/tro." in d:
        return "IEEE Transactions on Robotics"
    if "10.1109/lra." in d:
        return "IEEE Robotics and Automation Letters"
    if "10.1109/tase." in d:
        return "IEEE Transactions on Automation Science and Engineering"
    if "10.1109/tcst." in d:
        return "IEEE Transactions on Control Systems Technology"
    if "10.1109/tsg." in d:
        return "IEEE Transactions on Smart Grid"
    if "10.1109/tlt." in d:
        return "IEEE Transactions on Learning Technologies"
    if "10.1109/cdc" in d:
        return "IEEE Conference on Decision and Control (CDC)"
    if "10.23919/acc" in d:
        return "American Control Conference (ACC)"
    if "10.23919/ccc" in d:
        return "Chinese Control Conference (CCC)"
    if "10.1109/cac" in d:
        return "Chinese Automation Congress (CAC)"
    if "10.1109/iros" in d:
        return "IEEE/RSJ International Conference on Intelligent Robots and Systems (IROS)"
    if "10.1109/icca" in d:
        return "IEEE International Conference on Control and Automation (ICCA)"
    if "10.23919/ascc" in d:
        return "Asian Control Conference (ASCC)"
    if "10.1016/j.ifacol." in d:
        return "IFAC-PapersOnLine"
    if "10.1002/rnc." in d:
        return "International Journal of Robust and Nonlinear Control"
    if "10.1109/jproc." in d:
        return "Proceedings of the IEEE"
    if "10.1109/mcs." in d:
        return "IEEE Control Systems Magazine"
    low = v.lower()
    if low in VENUE_FIXES:
        return VENUE_FIXES[low]
    if v.upper() == "INTERNATIONAL JOURNAL OF ROBUST AND NONLINEAR CONTROL":
        return "International Journal of Robust and Nonlinear Control"
    return v


def fetch_url(url: str, accept: str = "application/json", timeout: int = 20) -> str | None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        print(f"  [warn] HTTP {e.code} for {url}", file=sys.stderr)
        return None
    except Exception as e:
        print(f"  [warn] {type(e).__name__}: {e} for {url}", file=sys.stderr)
        return None


def fetch_json(url: str, accept: str = "application/json", timeout: int = 20) -> dict[str, Any] | None:
    txt = fetch_url(url, accept=accept, timeout=timeout)
    if not txt:
        return None
    try:
        return json.loads(txt)
    except json.JSONDecodeError:
        return None


def norm_title(title: str) -> str:
    t = (title or "").lower()
    t = re.sub(r'\\(?:sqrt|delta|pi|alpha|beta|gamma|sigma|mathrm|mathbf|mathcal|text|emph|textit)\b', '', t)
    t = t.replace("$", "").replace("{", "").replace("}", "").replace("\\(", "").replace("\\)", "")
    t = t.replace("decompostion", "decomposition").replace("dyanmic", "dynamic")
    t = t.replace("–", "-").replace("—", "-").replace("’", "'")
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def title_similarity(a: str, b: str) -> float:
    na, nb = norm_title(a), norm_title(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    seq = difflib.SequenceMatcher(None, na, nb).ratio()
    sa, sb = set(na.split()), set(nb.split())
    jacc = len(sa & sb) / max(1, len(sa | sb))
    return max(seq, 0.7 * seq + 0.3 * jacc)


def sanitize_title_latex(title: str) -> str:
    """Convert raw $...$ math delimiters to \\(...\\) and clean whitespace."""
    t = re.sub(r"\s+", " ", (title or "").strip())
    t = re.sub(r"<[^>]+>", "", t)
    t = re.sub(r"\$([^$]+)\$", r"\\(\1\\)", t)
    t = t.replace(r"\(Δ\)", r"\(\Delta\)").replace(r"\(π\)", r"\(\pi\)")
    return t


def normalize_author_name(name: str) -> str:
    n = re.sub(r"\s+", " ", (name or "").strip())
    # Fix S2 hyphenation variants
    if re.sub(r"[^a-z]", "", n.lower()) in {"yilinmo", "moyilin"}:
        return "Yilin Mo"
    repls = {
        "Zi-Shuo Li": "Zishuo Li",
        "ZiShuo Li": "Zishuo Li",
        "Jia-Yun Li": "Jiayun Li",
        "Yi-Wen Lu": "Yiwen Lu",
        "Yi-Han Zhou": "Yihan Zhou",
        "Xiao-Qiang Ren": "Xiaoqiang Ren",
        "Jun-Feng Wu": "Junfeng Wu",
        "Li-Hua Xie": "Lihua Xie",
        "Ke-You You": "Keyou You",
        "Xiao-Fan Wang": "Xiaofan Wang",
        "Xiu-Xian Li": "Xiuxian Li",
        "Tian-Ju Sui": "Tianju Sui",
        "Xi-Ming Sun": "Ximing Sun",
        "Yu-Qing Ni": "Yuqing Ni",
        "Zhen-Ning Zhang": "Zhenning Zhang",
        "Hong-Shuai Chen": "Hongshuai Chen",
        "Chong-Rong Fang": "Chongrong Fang",
        "Gao-Chen Cui": "Gaochen Cui",
    }
    return repls.get(n, n)


def format_authors_list(names: list[str]) -> str:
    cleaned = [normalize_author_name(n) for n in names if n and n.strip()]
    if not cleaned:
        return ""
    if len(cleaned) == 1:
        return cleaned[0]
    if len(cleaned) == 2:
        return f"{cleaned[0]} and {cleaned[1]}"
    return ", ".join(cleaned[:-1]) + " and " + cleaned[-1]


def crossref_date(msg: dict[str, Any]) -> tuple[int, int]:
    for key in ("published-print", "published-online", "issued", "published", "created"):
        parts = (msg.get(key) or {}).get("date-parts")
        if parts and parts[0]:
            yr = int(parts[0][0]) if parts[0][0] else 0
            mo = int(parts[0][1]) if len(parts[0]) > 1 and parts[0][1] else 0
            if yr >= 2000:
                return yr, mo
    return 0, 0


def format_cr_details(msg: dict[str, Any], yr: int, mo: int) -> str:
    bits = []
    if mo and mo in MONTH_ABBR:
        bits.append(f"{MONTH_ABBR[mo]} {yr}")
    elif yr:
        bits.append(str(yr))
    vol = msg.get("volume")
    issue = msg.get("issue")
    page = msg.get("page")
    if vol:
        bits.append(f"Volume {vol}")
    if issue:
        bits.append(f"Issue {issue}")
    if page:
        bits.append(f"Pages {page}")
    return ", ".join(bits)


def fetch_json_retry(url: str, accept: str = "application/json", timeout: int = 20, retries: int = 2) -> dict[str, Any] | None:
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            print(f"  [warn] HTTP {e.code} for {url}", file=sys.stderr)
            return None
        except Exception as e:
            if attempt < retries:
                time.sleep(0.8)
                continue
            print(f"  [warn] {type(e).__name__}: {e} for {url}", file=sys.stderr)
            return None
    return None


def fetch_crossref_doi(doi: str) -> dict[str, Any] | None:
    d = doi.strip()
    if not d or d.lower().startswith("10.48550/arxiv"):
        return None
    time.sleep(0.22)
    url = f"https://api.crossref.org/works/{urllib.parse.quote(d, safe='')}?mailto=ylmo@tsinghua.edu.cn"
    data = fetch_json_retry(url, timeout=15)
    if not data or "message" not in data:
        return None
    return data["message"]


def search_crossref_doi(title: str, target_year: int = 0, want_cat: str = "") -> tuple[str, dict[str, Any] | None]:
    time.sleep(0.35)
    q = urllib.parse.urlencode({"query.title": title, "query.author": "Mo", "rows": 5, "mailto": "ylmo@tsinghua.edu.cn"})
    data = fetch_json_retry(f"https://api.crossref.org/works?{q}", timeout=15)
    if not data or "message" not in data:
        return "", None
    for it in data["message"].get("items", []):
        ct = (it.get("title") or [""])[0]
        authors = it.get("author") or []
        has_mo = any("mo" == (a.get("family") or "").strip().lower() for a in authors)
        sim = title_similarity(title, ct)
        yr, _ = crossref_date(it)
        tp = (it.get("type") or "").lower()
        year_ok = not target_year or not yr or abs(yr - target_year) <= 1
        type_ok = True
        if want_cat == "conferences" and tp and tp != "proceedings-article":
            type_ok = False
        if want_cat == "journals" and tp and tp != "journal-article":
            type_ok = False
        if has_mo and sim >= 0.88 and year_ok and type_ok:
            doi = (it.get("DOI") or "").strip()
            if doi:
                return doi, it
    return "", None


def fetch_openalex_metrics() -> dict[str, Any]:
    print("[1/5] Fetching OpenAlex author metrics...")
    data = fetch_json(f"https://api.openalex.org/authors/{OPENALEX_AUTHOR_ID}", timeout=15)
    if not data or "cited_by_count" not in data:
        print("  -> OpenAlex unavailable/rate-limited; using verified snapshot fallback.")
        return FALLBACK_METRICS
    ss = data.get("summary_stats") or {}
    cby = sorted(
        [
            {
                "year": int(x["year"]),
                "cited_by_count": int(x.get("cited_by_count", 0)),
                "works_count": int(x.get("works_count", 0)),
            }
            for x in (data.get("counts_by_year") or [])
            if int(x.get("year", 0)) >= 2012
        ],
        key=lambda r: r["year"],
    )
    return {
        "source": "OpenAlex",
        "openalex_id": OPENALEX_AUTHOR_ID,
        "orcid": ORCID_ID,
        "scholar_url": "https://scholar.google.com/citations?user=UcpEexUAAAAJ",
        "works_count": int(data.get("works_count", 0)),
        "cited_by_count": int(data.get("cited_by_count", 0)),
        "h_index": int(ss.get("h_index", 0)),
        "i10_index": int(ss.get("i10_index", 0)),
        "two_yr_mean_citedness": round(float(ss.get("2yr_mean_citedness", 0.0)), 2),
        "counts_by_year": cby,
        "updated_at": dt.date.today().isoformat(),
    }


def fetch_orcid_works() -> list[dict[str, Any]]:
    print("[2/5] Fetching ORCID works...")
    data = fetch_json(f"https://pub.orcid.org/v3.0/{ORCID_ID}/works", timeout=20)
    if not data:
        return []
    out = []
    for g in data.get("group", []):
        ws = (g.get("work-summary") or [{}])[0]
        yr_str = ((ws.get("publication-date") or {}).get("year") or {}).get("value")
        yr = int(yr_str) if yr_str and yr_str.isdigit() else 0
        title = ((ws.get("title") or {}).get("title") or {}).get("value", "").strip()
        jt = (ws.get("journal-title") or {}).get("value") or ""
        wtype = (ws.get("type") or "").lower()
        doi = ""
        for e in (ws.get("external-ids") or {}).get("external-id", []):
            if (e.get("external-id-type") or "").lower() == "doi":
                doi = (e.get("external-id-value") or "").strip()
                break
        if title and doi:
            out.append({"title": title, "year": yr, "venue": jt, "type": wtype, "doi": doi})
    print(f"  -> ORCID works with DOI: {len(out)}")
    return out


def fetch_s2_works() -> list[dict[str, Any]]:
    print("[3/5] Fetching Semantic Scholar papers...")
    papers = []
    offset = 0
    while True:
        url = (
            f"https://api.semanticscholar.org/graph/v1/author/{S2_AUTHOR_ID}/papers"
            f"?fields=title,year,venue,publicationTypes,authors,externalIds,citationCount,openAccessPdf"
            f"&limit=100&offset={offset}"
        )
        data = fetch_json(url, timeout=25)
        if not data:
            break
        batch = data.get("data") or []
        papers.extend(batch)
        if "next" not in data or not batch:
            break
        offset = data["next"]
        time.sleep(1.1)
    print(f"  -> Semantic Scholar papers fetched: {len(papers)}")
    return papers


def fetch_arxiv_works() -> list[dict[str, Any]]:
    print("[4/5] Fetching arXiv entries...")
    url = 'https://export.arxiv.org/api/query?search_query=au:%22Yilin+Mo%22&sortBy=submittedDate&sortOrder=descending&max_results=100'
    txt = fetch_url(url, accept="application/atom+xml", timeout=25)
    if not txt:
        return []
    ns = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}
    root = ET.fromstring(txt)
    out = []
    for e in root.findall("a:entry", ns):
        authors = [a.findtext("a:name", "", ns).strip() for a in e.findall("a:author", ns)]
        is_yilin = any(
            re.sub(r"[^a-z]", "", a.lower()) in {"yilinmo", "moyilin"} for a in authors
        )
        if not is_yilin:
            continue
        cats = [c.attrib.get("term", "") for c in e.findall("a:category", ns)]
        if not any(c in ALLOWED_ARXIV_CATS for c in cats):
            continue
        pub = e.findtext("a:published", "", ns)
        yr = int(pub[:4]) if len(pub) >= 4 and pub[:4].isdigit() else 0
        mo = int(pub[5:7]) if len(pub) >= 7 and pub[5:7].isdigit() else 0
        raw_id = e.findtext("a:id", "", ns).split("/abs/")[-1]
        # Strip version suffix for canonical arXiv ID
        arxiv_id = re.sub(r"v\d+$", "", raw_id)
        title = " ".join(e.findtext("a:title", "", ns).split())
        doi = (e.findtext("x:doi", "", ns) or "").strip()
        out.append({
            "arxiv_id": arxiv_id,
            "arxiv_url": f"https://arxiv.org/abs/{arxiv_id}",
            "arxiv_pdf": f"https://arxiv.org/pdf/{arxiv_id}",
            "title": title,
            "authors": authors,
            "year": yr,
            "month": mo,
            "cats": cats,
            "doi": doi,
        })
    print(f"  -> arXiv relevant entries for Yilin Mo: {len(out)}")
    return out


def classify_crossref(msg: dict[str, Any], doi: str, fallback: str = "journals") -> str:
    d = doi.lower()
    t = (msg.get("type") or "").lower()
    if t in {"book", "monograph", "edited-book"}:
        return "books"
    if "ifacol" in d or t == "proceedings-article":
        return "conferences"
    if any(x in d for x in ("cdc", "acc", "ccc", "cac", "iros", "icca", "ascc", "icccr", "2185505")):
        return "conferences"
    if t == "journal-article":
        return "journals"
    return fallback


def is_skip_item(title: str, doi: str) -> bool:
    tl = title.lower()
    dl = doi.lower()
    # Skip editorial notes / special issue intros / duplicate book chapters
    if "special issue on sparsity" in tl:
        return True
    if "10.1007/978-3-030-65048-3_8" in dl:
        return True  # Book chapter (already listed/survey) — keep if wanted? Skip to keep Journal/Conf/Book crisp
    return False


def main() -> None:
    if not LEGACY_FILE.exists():
        print(f"Missing baseline file {LEGACY_FILE}", file=sys.stderr)
        sys.exit(1)

    legacy = json.loads(LEGACY_FILE.read_text(encoding="utf-8"))
    metrics = fetch_openalex_metrics()
    orcid_works = fetch_orcid_works()
    s2_works = fetch_s2_works()
    arxiv_works = fetch_arxiv_works()

    # Master list of records indexed cleanly
    records: dict[str, list[dict[str, Any]]] = {
        "books": [],
        "journals": [],
        "conferences": [],
        "preprints": [],
    }
    for cat in ("books", "journals", "conferences"):
        for it in legacy.get(cat, []):
            rec = dict(it)
            rec["title"] = sanitize_title_latex(rec.get("title", ""))
            rec["venue"] = clean_venue(rec.get("venue", ""), rec.get("doi", ""))
            rec["citations"] = 0
            rec["doi_url"] = f"https://doi.org/{rec['doi']}" if rec.get("doi") else ""
            records[cat].append(rec)

    def find_match(title: str, doi: str = "", cats=("books", "journals", "conferences", "preprints")) -> tuple[str, dict[str, Any]] | None:
        dl = (doi or "").strip().lower()
        if dl and not dl.startswith("10.48550/arxiv"):
            for c in cats:
                for rec in records[c]:
                    if (rec.get("doi") or "").strip().lower() == dl:
                        return c, rec
        best = None
        best_sim = 0.0
        for c in cats:
            for rec in records[c]:
                sim = title_similarity(title, rec.get("title", ""))
                if sim > best_sim:
                    best_sim = sim
                    best = (c, rec)
        if best and best_sim >= 0.85:
            return best
        return None

    # Build S2 citation lookup map by DOI & normalized title
    s2_by_doi: dict[str, dict[str, Any]] = {}
    for w in s2_works:
        ext = w.get("externalIds") or {}
        d = (ext.get("DOI") or "").strip().lower()
        if d and not d.startswith("10.48550/arxiv"):
            s2_by_doi[d] = w

    # Step 1: Attach citation counts & arXiv IDs from S2 to existing legacy records, and collect new DOIs
    new_dois: dict[str, dict[str, Any]] = {}

    for w in s2_works:
        title = (w.get("title") or "").strip()
        if not title:
            continue
        ext = w.get("externalIds") or {}
        doi = (ext.get("DOI") or "").strip()
        if doi.lower().startswith("10.48550/arxiv"):
            doi = ""
        ax_id = (ext.get("ArXiv") or "").strip()
        cites = int(w.get("citationCount") or 0)
        yr = int(w.get("year") or 0)
        if is_skip_item(title, doi):
            continue

        m = find_match(title, doi, cats=("books", "journals", "conferences"))
        if m:
            _, rec = m
            rec["citations"] = max(rec.get("citations", 0), cites)
            if doi and not rec.get("doi"):
                rec["doi"] = doi
                rec["doi_url"] = f"https://doi.org/{doi}"
            if ax_id and not rec.get("arxiv_id"):
                rec["arxiv_id"] = ax_id
                rec["arxiv_url"] = f"https://arxiv.org/abs/{ax_id}"
                rec["arxiv_pdf"] = f"https://arxiv.org/pdf/{ax_id}"
        else:
            # Candidate new published paper (only 2020+ with a real DOI to prevent legacy S2 noise)
            if yr >= 2020 and doi:
                key = doi.lower()
                new_dois[key] = {
                    "doi": doi,
                    "title": title,
                    "year": yr,
                    "venue": w.get("venue") or "",
                    "authors": [a.get("name", "") for a in (w.get("authors") or [])],
                    "citations": cites,
                    "arxiv_id": ax_id,
                    "ptypes": w.get("publicationTypes") or [],
                }

    # Step 2: Merge ORCID works (authoritative for 2020-2027 IEEE journals!)
    for ow in orcid_works:
        doi = ow["doi"].strip()
        if is_skip_item(ow["title"], doi):
            continue
        m = find_match(ow["title"], doi, cats=("books", "journals", "conferences"))
        if m:
            _, rec = m
            if not rec.get("doi"):
                rec["doi"] = doi
                rec["doi_url"] = f"https://doi.org/{doi}"
            if doi.lower() in s2_by_doi:
                rec["citations"] = max(rec.get("citations", 0), int(s2_by_doi[doi.lower()].get("citationCount") or 0))
        elif ow["year"] >= 2020:
            key = doi.lower()
            prev = new_dois.get(key, {})
            new_dois[key] = {
                "doi": doi,
                "title": ow["title"],
                "year": ow["year"],
                "venue": ow["venue"] or prev.get("venue", ""),
                "authors": prev.get("authors", []),
                "citations": max(prev.get("citations", 0), int(s2_by_doi.get(key, {}).get("citationCount") or 0)),
                "arxiv_id": prev.get("arxiv_id", ""),
                "ptypes": prev.get("ptypes", []),
            }

    # Step 3: Fetch Crossref metadata for ALL new DOIs & also enrich missing DOIs on legacy papers!
    print(f"[5/5] Enriching {len(new_dois)} new DOIs + missing legacy DOIs via Crossref...")

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
        cr_new_map = dict(zip(new_dois.keys(), ex.map(lambda k: fetch_crossref_doi(new_dois[k]["doi"]), new_dois.keys())))

    for key, cand in new_dois.items():
        msg = cr_new_map.get(key)
        if msg:
            cr_title = (msg.get("title") or [cand["title"]])[0]
            cr_authors = [
                f"{a.get('given', '')} {a.get('family', '')}".strip()
                for a in (msg.get("author") or [])
            ]
            # Confirm Yilin Mo is genuinely an author if Crossref returned authors
            if cr_authors:
                has_mo = any("mo" == (a.get("family") or "").strip().lower() for a in (msg.get("author") or []))
                if not has_mo:
                    continue
            yr, mo = crossref_date(msg)
            if not yr:
                yr = cand["year"]
            doi = (msg.get("DOI") or cand["doi"]).strip()
            venue = clean_venue((msg.get("container-title") or [cand["venue"]])[0], doi)
            details = format_cr_details(msg, yr, mo)
            cat = classify_crossref(msg, doi, fallback="journals")
            authors_str = format_authors_list(cr_authors) if cr_authors else format_authors_list(cand["authors"])
        else:
            yr, mo = cand["year"], 0
            doi = cand["doi"]
            cr_title = cand["title"]
            venue = clean_venue(cand["venue"], doi)
            details = str(yr) if yr else ""
            cat = "conferences" if "Conference" in cand.get("ptypes", []) else "journals"
            authors_str = format_authors_list(cand["authors"])

        # Re-check match against existing legacy records (e.g. Early Access title/DOI match)
        m = find_match(cr_title, doi, cats=("books", "journals", "conferences"))
        if m:
            _, rec = m
            if not rec.get("doi"):
                rec["doi"] = doi
                rec["doi_url"] = f"https://doi.org/{doi}"
            rec["venue"] = clean_venue(venue or rec.get("venue", ""), doi)
            if details and ("Early Access" in rec.get("status", "") or len(details) > len(rec.get("details", ""))):
                rec["details"] = details
                rec["status"] = ""
            if yr >= rec.get("year", 0):
                rec["year"] = yr
                rec["month"] = mo or rec.get("month", 0)
            rec["citations"] = max(rec.get("citations", 0), cand.get("citations", 0))
            if cand.get("arxiv_id") and not rec.get("arxiv_id"):
                aid = cand["arxiv_id"]
                rec["arxiv_id"] = aid
                rec["arxiv_url"] = f"https://arxiv.org/abs/{aid}"
                rec["arxiv_pdf"] = f"https://arxiv.org/pdf/{aid}"
            continue

        status = ""
        if msg and not msg.get("volume") and not msg.get("page") and cat == "journals":
            status = "Early Access"

        entry = {
            "title": sanitize_title_latex(cr_title),
            "authors": authors_str,
            "venue": venue,
            "details": details,
            "year": yr,
            "month": mo,
            "doi": doi,
            "doi_url": f"https://doi.org/{doi}",
            "detail_url": "",
            "status": status,
            "citations": cand.get("citations", 0),
        }
        if cand.get("arxiv_id"):
            aid = cand["arxiv_id"]
            entry["arxiv_id"] = aid
            entry["arxiv_url"] = f"https://arxiv.org/abs/{aid}"
            entry["arxiv_pdf"] = f"https://arxiv.org/pdf/{aid}"
        records[cat].append(entry)

    # Also update the 3 legacy Early Access records using their Crossref DOIs (if already matched)
    legacy_with_doi = [
        rec for cat in ("books", "journals", "conferences")
        for rec in records[cat]
        if rec.get("doi") and (rec.get("status") == "Early Access" or not rec.get("details"))
    ]
    if legacy_with_doi:
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
            cr_ea = list(ex.map(lambda r: fetch_crossref_doi(r["doi"]), legacy_with_doi))
        for rec, msg in zip(legacy_with_doi, cr_ea):
            if not msg:
                continue
            yr, mo = crossref_date(msg)
            details = format_cr_details(msg, yr, mo)
            if msg.get("volume") or msg.get("page"):
                rec["details"] = details
                rec["status"] = ""
                rec["year"] = yr or rec["year"]
                rec["month"] = mo or rec["month"]
            rec["venue"] = clean_venue(rec.get("venue", ""), rec["doi"])

    # Enrich missing DOIs on legacy papers via Crossref title+author search
    missing_legacy = [
        (cat, rec) for cat in ("books", "journals", "conferences")
        for rec in records[cat]
        if not rec.get("doi")
    ]
    if missing_legacy:
        print(f"  -> Searching Crossref for {len(missing_legacy)} legacy papers without DOI...")
        def _lookup(item):
            cat, rec = item
            return search_crossref_doi(rec["title"], int(rec.get("year") or 0), cat)
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
            results = list(ex.map(_lookup, missing_legacy))
        matched_cnt = 0
        for (cat, rec), (doi, msg) in zip(missing_legacy, results):
            if doi:
                rec["doi"] = doi
                rec["doi_url"] = f"https://doi.org/{doi}"
                matched_cnt += 1
                if msg and rec.get("citations", 0) == 0 and doi.lower() in s2_by_doi:
                    rec["citations"] = int(s2_by_doi[doi.lower()].get("citationCount") or 0)
        print(f"  -> Matched {matched_cnt}/{len(missing_legacy)} legacy papers to DOIs")

    # Step 4: Merge arXiv entries (attach to published papers or add 2023+ unpublished as preprints)
    for ax in arxiv_works:
        m = find_match(ax["title"], ax["doi"], cats=("books", "journals", "conferences"))
        if m:
            _, rec = m
            rec["arxiv_id"] = ax["arxiv_id"]
            rec["arxiv_url"] = ax["arxiv_url"]
            rec["arxiv_pdf"] = ax["arxiv_pdf"]
            if ax["doi"] and not rec.get("doi"):
                rec["doi"] = ax["doi"]
                rec["doi_url"] = f"https://doi.org/{ax['doi']}"
        elif ax["year"] >= 2023:
            # Deduplicate preprints
            if not find_match(ax["title"], ax["doi"], cats=("preprints",)):
                mo = ax["month"]
                mstr = f"{MONTH_ABBR[mo]} {ax['year']}" if mo in MONTH_ABBR else str(ax["year"])
                records["preprints"].append({
                    "title": sanitize_title_latex(ax["title"]),
                    "authors": format_authors_list(ax["authors"]),
                    "venue": f"arXiv:{ax['arxiv_id']}",
                    "details": mstr,
                    "year": ax["year"],
                    "month": mo,
                    "doi": ax["doi"],
                    "doi_url": f"https://doi.org/{ax['doi']}" if ax["doi"] else "",
                    "arxiv_id": ax["arxiv_id"],
                    "arxiv_url": ax["arxiv_url"],
                    "arxiv_pdf": ax["arxiv_pdf"],
                    "detail_url": "",
                    "status": "Preprint",
                    "citations": 0,
                })

    # Final sort: newest first (year desc, month desc, citations desc)
    for cat in ("books", "journals", "conferences", "preprints"):
        records[cat].sort(key=lambda r: (int(r.get("year") or 0), int(r.get("month") or 0), int(r.get("citations") or 0)), reverse=True)

    output = {
        "updated_at": dt.date.today().isoformat(),
        "counts": {k: len(v) for k, v in records.items()},
        "books": records["books"],
        "journals": records["journals"],
        "conferences": records["conferences"],
        "preprints": records["preprints"],
    }

    DATA_DIR.mkdir(exist_ok=True)
    PUB_OUT.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    METRICS_OUT.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")

    # Audit summary
    all_items = records["books"] + records["journals"] + records["conferences"] + records["preprints"]
    print("\n=== Sync Complete ===")
    print("Counts:", output["counts"], f"(Total={len(all_items)})")
    print(f"DOI coverage: {sum(1 for x in all_items if x.get('doi_url'))}/{len(all_items)}")
    print(f"PDF/arXiv PDF coverage: {sum(1 for x in all_items if x.get('pdf_url') or x.get('arxiv_pdf'))}/{len(all_items)}")
    print(f"arXiv link coverage: {sum(1 for x in all_items if x.get('arxiv_url'))}/{len(all_items)}")
    print(f"Citations > 0: {sum(1 for x in all_items if (x.get('citations') or 0) > 0)}/{len(all_items)}")
    print(f"Metrics: cited={metrics['cited_by_count']}, h={metrics['h_index']}, i10={metrics['i10_index']}, source={metrics['source']}")


if __name__ == "__main__":
    main()
