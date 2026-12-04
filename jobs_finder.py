"""
Remote Job Finder (built 4 Dec 2026): Ashby + Greenhouse + Lever public job APIs -> remote roles Francis can
take from Nigeria -> "Remote jobs" tab on the Opportunity Engine sheet, sorted by pay. No API key, no Serper credits.

  python jobs_finder.py               # scan every company, write new matches to the sheet + output/jobs_<date>.csv
  python jobs_finder.py --dry-run     # print only
  python jobs_finder.py --europe      # also keep Europe/UK-only remote roles (need right to work; off by default)

Ashby trick: api.ashbyhq.com/posting-api/job-board/<company>?includeCompensation=true lists every job with pay.
"""
import argparse, csv, datetime as dt, html, json, re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

from common import HERE, OUT, UA, load_env, sheet_append

TAB = "Remote jobs"
COLUMNS = ["Date found", "Company", "Title", "Lane", "Fit", "Where (remote scope)", "Pay (USD/yr)", "Pay min",
           "Posted", "Apply link", "Board", "Status", "Notes", "Key"]
BOARDS_FILE = HERE / "jobs_boards.json"

# ---------- what counts as a fit (title words) ----------
LANES = {
    "AI training / eval": (5, ["ai trainer", "ai tutor", "annotat", "data label", "labeling", "labelling", "rater",
                               "evaluator", "evaluation", "red team", "red-team", "rlhf", "prompt", "model behavior",
                               "ai writer", "content reviewer", "data specialist", "expert contributor",
                               "subject matter expert", "domain expert", "ai trainer", "freelance", "contractor"]),
    "Language (Yoruba/Africa)": (5, ["yoruba", "nigeria", "nigerian", "pidgin", "west africa", "africa"]),
    "ML / AI engineering": (4, ["machine learning", "ml engineer", "ai engineer", "applied ai", "computer vision",
                                "data scien", "deep learning", "llm", "genai", "generative ai", "applied scientist",
                                "research engineer", "mlops", "ai developer"]),
    "Automation / solutions": (4, ["automation", "solutions engineer", "forward deployed", "implementation",
                                   "integration", "technical support", "support engineer", "customer success",
                                   "onboarding", "technical account", "solutions consultant", "sales engineer",
                                   "developer advocate", "developer relations", "python"]),
    "Content / media / voice": (4, ["content", "video", "editor", "copywrit", "writer", "social media", "community",
                                    "creator", "voice", "narrat", "podcast", "broadcast", "producer", "ugc",
                                    "storytell", "motion design", "creative"]),
    "Marketing / growth": (3, ["marketing", "growth", "seo", "lifecycle", "brand", "partnerships", "ads ",
                               "paid social", "performance market", "demand gen"]),
    "Engineering (mech/robotics)": (3, ["mechatronic", "robotic", "mechanical", "hardware", "controls engineer",
                                        "embedded", "firmware", "reliability", "predictive maintenance", "digital twin",
                                        "simulation"]),
    "Software (junior-friendly)": (2, ["software engineer", "software developer", "backend", "full stack",
                                       "full-stack", "frontend", "data engineer", "qa engineer", "test automation",
                                       "developer"]),
    "Ops / analyst": (2, ["operations", "ops associate", "coordinator", "research assistant", "analyst",
                          "project manager", "program associate", "associate"]),
}
# Roles that need a licence/degree Francis doesn't hold: dropped
NEEDS_CREDENTIAL = re.compile(r"physician|\bmd\b|m\.d\.|doctor|dermatolog|anesthes|radiolog|cardiolog|oncolog|surgeon|"
    r"surgery|psychiatr|psycholog|therap|nurse|nursing|pharmac|dentist|dental|veterinar|clinical|clinician|medical|"
    r"medicine|healthcare expert|attorney|lawyer|legal|paralegal|law\b|justice|\bcpa\b|accountant|tax |actuar|"
    r"board-certified|board certified|ph\.?d|economist|equity analyst|investment bank|treasury|fp&a|investor relations|"
    r"m&a|underwrit|financ|valuation|investment|quickbooks|bookkeep|coach|bioinformatic|genomic|health science|"
    r"chemist|biolog|patholog|epidemiolog|teacher|tutor \(certified|licensed|registered|"
    r"german|french|spanish|portuguese|italian|japanese|korean|mandarin|chinese|arabic|hindi|vietnamese|uzbek|"
    r"turkish|polish|dutch|swedish|russian|ukrainian|thai|indonesian|tagalog|bengali|urdu|swahili|amharic|hausa|igbo", re.I)
# Francis's own domains: these lift the score
HIS_DOMAINS = re.compile(r"mechanic|mechatron|robot|engineer|physics|python|machine learning|\bml\b|data scien|"
    r"computer vision|video|media|broadcast|journalis|news|voice|audio|content|writ|yoruba|nigeria|africa|"
    r"automation|ai video|creative|marketing|ads\b|predictive maintenance|digital twin|sensor|control", re.I)
TOO_SENIOR = re.compile(r"\b(senior|sr\.?|staff|principal|director|head of|vp|vice president|chief|lead|manager ii|"
                        r"distinguished|fellow|partner)\b", re.I)
JUNIOR_OK = re.compile(r"\b(junior|jr\.?|associate|entry|graduate|new grad|intern|apprentice|i)\b", re.I)

# ---------- where: keep only roles open from Nigeria ----------
OPEN = re.compile(r"worldwide|anywhere|global|international|emea|africa|nigeria|lagos|abuja|all locations|"
                  r"remote\s*$|^remote$|fully remote|remote[- ]first|distributed|any location|timezone|utc|gmt|wat|cet", re.I)
EUROPE = re.compile(r"europe|\beu\b|emea|uk|united kingdom|germany|netherlands|ireland|portugal|spain|poland|"
                    r"estonia|sweden|london|berlin|amsterdam|lisbon|cet", re.I)
CLOSED = re.compile(r"united states|\bus\b|\busa\b|u\.s\.|north america|americas|canada|latam|latin america|brazil|"
                    r"mexico|argentina|colombia|india|apac|asia|australia|new zealand|singapore|japan|korea|"
                    r"philippines|china|israel|\bca\b|\bny\b|new york|san francisco|seattle|austin|boston|chicago|"
                    r"denver|los angeles|toronto|vancouver|montreal|bangalore|bengaluru|hyderabad|tokyo|sydney|ontario|quebec|"
                    r"british columbia|alberta|california|texas|florida|washington|\bamer\b|us only|us-only", re.I)


def remote_scope(loc_text, is_remote, workplace, europe_ok):
    t = (loc_text or "").strip()
    wp = (workplace or "").lower()
    if not (is_remote or "remote" in wp or "remote" in t.lower() or re.search(r"anywhere|worldwide", t, re.I)):
        return None
    if re.search(r"africa|nigeria|lagos|abuja", t, re.I):
        return "Africa / Nigeria"
    if re.search(r"worldwide|anywhere|global|all locations|any location", t, re.I):
        return "Worldwide"
    if re.search(r"emea", t, re.I):
        return "EMEA"
    if CLOSED.search(t):
        return None
    if EUROPE.search(t):
        return "Europe/UK (check right to work)" if europe_ok else None
    if re.fullmatch(r"\s*(remote|fully remote|remote[- ]first|distributed)?\s*", t, re.I):
        return "Remote (no country given)"
    if OPEN.search(t):
        return "Remote (" + t[:40] + ")"
    return None


def fit_of(title, text=""):
    tl = " " + title.lower() + " "
    best, lane = 0, ""
    for name, (w, words) in LANES.items():
        if any(k in tl for k in words) and w > best:
            best, lane = w, name
    if not best or NEEDS_CREDENTIAL.search(title):
        return 0, ""
    if HIS_DOMAINS.search(title):
        best += 2
    if TOO_SENIOR.search(title) and not JUNIOR_OK.search(title):
        best -= 3          # still listed if the lane is strong, but sinks
    if re.search(r"yoruba|nigeria|africa", text, re.I):
        best += 2
    return best, lane


# ---------- pay ----------
PERIOD = {"1 YEAR": 1, "1 MONTH": 12, "1 WEEK": 50, "1 DAY": 230, "1 HOUR": 2000}
MONEY = re.compile(r"\$\s?(\d{2,3}(?:,\d{3})+|\d{2,3}(?:\.\d)?\s?[kK]|\d{2,3})(?:\s?(?:-|–|to)\s?\$?\s?(\d{2,3}(?:,\d{3})+|\d{2,3}(?:\.\d)?\s?[kK]|\d{2,3}))?\s*(?:/|per\s)?\s*(hr|hour|year|yr|annum|month|mo)?", re.I)


def _num(s):
    s = s.replace(",", "").strip()
    return float(s[:-1].strip()) * 1000 if s[-1:].lower() == "k" else float(s)


def pay_from_text(text):
    """Best-effort annual USD from '$120K - $150K', '$45/hr', '$80,000 per year'."""
    for m in MONEY.finditer(text or ""):
        lo = _num(m.group(1)); hi = _num(m.group(2)) if m.group(2) else lo
        unit = (m.group(3) or "").lower()
        if unit in ("hr", "hour"): mult = 2000
        elif unit in ("month", "mo"): mult = 12
        elif lo >= 10000: mult = 1
        elif lo < 500 and unit == "": continue          # stray "$20" with no unit
        else: mult = 1
        lo, hi = lo * mult, hi * mult
        if 5000 <= lo <= 1_000_000:
            return int(lo), f"${int(lo/1000)}k–${int(hi/1000)}k" + (f" ({m.group(0).strip()})" if mult != 1 else "")
    return 0, ""


def ashby_pay(c):
    if not c:
        return 0, ""
    for comp in c.get("summaryComponents") or []:
        if comp.get("compensationType") == "Salary" and comp.get("minValue"):
            mult = PERIOD.get(comp.get("interval"), 1)
            lo, hi = comp["minValue"] * mult, (comp.get("maxValue") or comp["minValue"]) * mult
            cur = comp.get("currencyCode") or "USD"
            return int(lo) if cur == "USD" else 0, (c.get("scrapeableCompensationSalarySummary") or "") + ("" if cur == "USD" else f" {cur}")
    return 0, c.get("compensationTierSummary") or ""


def strip_html(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or "")))


# ---------- boards ----------
def get(url):
    try:
        r = requests.get(url, headers=UA, timeout=40)
        return r.json() if r.status_code == 200 else None
    except (requests.RequestException, ValueError):
        return None


def fetch_ashby(slug):
    d = get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true")
    if not d or "jobs" not in d:
        return None
    out = []
    for j in d["jobs"]:
        if j.get("isListed") is False:
            continue
        locs = [j.get("location") or ""] + [s.get("location", "") for s in j.get("secondaryLocations") or []]
        country = ((j.get("address") or {}).get("postalAddress") or {}).get("addressCountry") or ""
        lo, pay = ashby_pay(j.get("compensation"))
        out.append(dict(title=j.get("title", ""), loc=" | ".join(x for x in locs if x) + (f" | {country}" if country else ""),
                        remote=bool(j.get("isRemote")), workplace=j.get("workplaceType") or "", pay_min=lo, pay=pay,
                        posted=(j.get("publishedAt") or "")[:10], url=j.get("jobUrl") or j.get("applyUrl") or "",
                        text=(j.get("descriptionPlain") or "")[:4000]))
    return out


def fetch_greenhouse(slug):
    d = get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")
    if not d or "jobs" not in d:
        return None
    out = []
    for j in d["jobs"]:
        loc = (j.get("location") or {}).get("name") or ""
        txt = strip_html(j.get("content") or "")
        lo, pay = pay_from_text(txt)
        out.append(dict(title=j.get("title", ""), loc=loc, remote="remote" in loc.lower(), workplace="",
                        pay_min=lo, pay=pay, posted=(j.get("first_published") or j.get("updated_at") or "")[:10],
                        url=j.get("absolute_url") or "", text=txt[:4000]))
    return out


def fetch_lever(slug):
    d = get(f"https://api.lever.co/v0/postings/{slug}?mode=json")
    if not isinstance(d, list):
        return None
    out = []
    for j in d:
        cat = j.get("categories") or {}
        locs = [cat.get("location") or ""] + list(cat.get("allLocations") or [])
        sr = j.get("salaryRange") or {}
        lo, pay = 0, ""
        if sr.get("min") and (sr.get("currency") or "USD") == "USD":
            mult = {"per-year-salary": 1, "per-month-salary": 12, "per-hour-wage": 2000}.get(sr.get("interval"), 1)
            lo, pay = int(sr["min"] * mult), f"${int(sr['min']*mult/1000)}k–${int((sr.get('max') or sr['min'])*mult/1000)}k"
        txt = (j.get("descriptionPlain") or "") + " " + (j.get("additionalPlain") or "")
        if not lo:
            lo, pay = pay_from_text(txt)
        created = j.get("createdAt")
        out.append(dict(title=j.get("text", ""), loc=" | ".join(dict.fromkeys(x for x in locs if x)),
                        remote=(j.get("workplaceType") == "remote"), workplace=j.get("workplaceType") or "",
                        pay_min=lo, pay=pay, posted=dt.datetime.fromtimestamp(created / 1000, dt.UTC).strftime("%Y-%m-%d") if created else "",
                        url=j.get("hostedUrl") or j.get("applyUrl") or "", text=txt[:4000]))
    return out


# ---------- remote-job feeds (already filtered to roles open from Nigeria / worldwide) ----------
def _ts(x):
    try:
        return dt.datetime.fromtimestamp(int(x), dt.UTC).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return str(x or "")[:10]


def feed_himalayas(cutoff, max_pages=200):
    """Himalayas search, country=Nigeria (includes worldwide roles), newest first."""
    out = []
    for page in range(1, max_pages + 1):
        d = get(f"https://himalayas.app/jobs/api/search?country=Nigeria&sort=recent&page={page}")
        js = (d or {}).get("jobs") or []
        if not js:
            break
        for j in js:
            per = (j.get("salaryPeriod") or "annual").lower()
            mult = {"annual": 1, "yearly": 1, "monthly": 12, "hourly": 2000, "weekly": 50}.get(per, 1)
            lo = int(float(j.get("minSalary") or 0) * mult) if (j.get("currency") or "USD") == "USD" else 0
            hi = int(float(j.get("maxSalary") or 0) * mult) if lo else 0
            restr = j.get("locationRestrictions") or []
            scope = "Worldwide" if not restr else ("Africa / Nigeria" if len(restr) < 40 else "EMEA incl. Nigeria")
            out.append(dict(title=j.get("title", ""), company=j.get("companyName", ""), board="himalayas", scope=scope,
                            loc=", ".join(restr[:6]) + (" …" if len(restr) > 6 else ""), pay_min=lo,
                            pay=(f"${float(j.get('minSalary')):.0f}–{float(j.get('maxSalary') or j.get('minSalary')):.0f}/hr (≈${lo//1000}k/yr)"
                                 if per == "hourly" else f"${lo//1000}k–${hi//1000}k") if lo else "", posted=_ts(j.get("pubDate")),
                            url=j.get("applicationLink") or j.get("guid") or "", text=j.get("excerpt") or ""))
        if out and out[-1]["posted"] and out[-1]["posted"] < cutoff:
            break
    return out


def feed_remotive():
    d = get("https://remotive.com/api/remote-jobs") or {}
    out = []
    for j in d.get("jobs") or []:
        loc = j.get("candidate_required_location") or ""
        scope = remote_scope(loc or "Worldwide", True, "remote", False)
        if not scope:
            continue
        lo, pay = pay_from_text(j.get("salary") or "")
        out.append(dict(title=j.get("title", ""), company=j.get("company_name", "").strip(), board="remotive", scope=scope,
                        loc=loc, pay_min=lo, pay=pay or (j.get("salary") or ""), posted=(j.get("publication_date") or "")[:10],
                        url=j.get("url", ""), text=strip_html(j.get("description") or "")[:3000]))
    return out


def feed_jobicy():
    out, seen = [], set()
    for geo in ("anywhere", "africa", "nigeria", "emea"):
        d = get(f"https://jobicy.com/api/v2/remote-jobs?count=100&geo={geo}") or {}
        for j in d.get("jobs") or []:
            if j.get("url") in seen:
                continue
            seen.add(j.get("url"))
            loc = j.get("jobGeo") or ""
            scope = remote_scope(loc if loc.lower() != "anywhere" else "Worldwide", True, "remote", False)
            if not scope:
                continue
            per = (j.get("salaryPeriod") or "yearly").lower()
            mult = {"yearly": 1, "monthly": 12, "hourly": 2000, "weekly": 50}.get(per, 1)
            lo = int(float(j.get("salaryMin") or j.get("annualSalaryMin") or 0) * mult) if (j.get("salaryCurrency") or "USD") == "USD" else 0
            out.append(dict(title=html.unescape(j.get("jobTitle", "")), company=j.get("companyName", ""), board="jobicy",
                            scope=scope, loc=loc, pay_min=lo, pay=f"${lo//1000}k+" if lo else "",
                            posted=(j.get("pubDate") or "")[:10], url=j.get("url", ""), text=j.get("jobExcerpt") or ""))
    return out


def feed_remoteok():
    d = get("https://remoteok.com/api") or []
    out = []
    for j in d[1:] if isinstance(d, list) else []:
        loc = j.get("location") or "Worldwide"
        scope = remote_scope(loc, True, "remote", False)
        if not scope:
            continue
        lo = int(j.get("salary_min") or 0)
        out.append(dict(title=j.get("position", ""), company=j.get("company", ""), board="remoteok", scope=scope, loc=loc,
                        pay_min=lo, pay=f"${lo//1000}k–${int(j.get('salary_max') or lo)//1000}k" if lo else "",
                        posted=(j.get("date") or "")[:10], url=j.get("url", ""), text=strip_html(j.get("description") or "")[:3000]))
    return out


FETCH = {"ashby": fetch_ashby, "greenhouse": fetch_greenhouse, "lever": fetch_lever}


def scan_company(slug, known):
    boards = known.get(slug)
    tries = boards if boards is not None else list(FETCH)
    found, jobs = [], []
    for b in tries:
        res = FETCH[b](slug)
        if res is not None:
            found.append(b)
            jobs += [{**j, "company": slug, "board": b} for j in res]
    return slug, found, jobs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--europe", action="store_true", help="keep Europe/UK-only remote roles too")
    ap.add_argument("--max-age", type=int, default=45, help="skip postings older than this many days")
    ap.add_argument("--min-fit", type=int, default=2)
    a = ap.parse_args()

    slugs = [l.strip().lower() for l in (HERE / "jobs_companies.txt").read_text(encoding="utf-8").splitlines()
             if l.strip() and not l.startswith("#")]
    slugs = list(dict.fromkeys(slugs))
    known = json.loads(BOARDS_FILE.read_text()) if BOARDS_FILE.exists() else {}
    # re-probe dead slugs once a month: stored as [] with a date
    stamp = known.pop("_probed", {})
    today = dt.date.today()
    for s, d in list(stamp.items()):
        if known.get(s) == [] and (today - dt.date.fromisoformat(d)).days > 30:
            known.pop(s, None)

    with ThreadPoolExecutor(12) as ex:
        results = list(ex.map(lambda s: scan_company(s, known), slugs))

    all_jobs = []
    for slug, boards, jobs in results:
        if slug not in known:
            stamp[slug] = today.isoformat()
        known[slug] = boards
        all_jobs += jobs
    BOARDS_FILE.write_text(json.dumps({**dict(sorted(known.items())), "_probed": stamp}, indent=0))
    live = sum(1 for s in slugs if known.get(s))
    print(f"Companies with a live board: {live}/{len(slugs)} · postings read: {len(all_jobs)}")

    cutoff = (today - dt.timedelta(days=a.max_age)).isoformat()
    for name, fn in (("himalayas", lambda: feed_himalayas(cutoff)), ("remotive", feed_remotive),
                     ("jobicy", feed_jobicy), ("remoteok", feed_remoteok)):
        try:
            got = fn(); all_jobs += got; print(f"{name}: {len(got)} remote postings open from Nigeria")
        except Exception as e:  # one feed failing never stops the run
            print(f"{name}: failed ({e})")
    rows, seen = [], set()
    for j in all_jobs:
        k = (j["company"].lower().strip(), j["title"].lower().strip())
        if k in seen:
            continue
        seen.add(k)
        if j["posted"] and j["posted"] < cutoff:
            continue
        scope = j.get("scope") or remote_scope(j["loc"], j["remote"], j["workplace"], a.europe)
        if not scope:
            continue
        fit, lane = fit_of(j["title"], j["text"])
        if fit < a.min_fit:
            continue
        rows.append({"Date found": today.isoformat(), "Company": j["company"], "Title": j["title"], "Lane": lane,
                     "Fit": fit, "Where (remote scope)": f'{scope} · {j["loc"][:60]}', "Pay (USD/yr)": j["pay"],
                     "Pay min": j["pay_min"] or "", "Posted": j["posted"], "Apply link": j["url"], "Board": j["board"],
                     "Status": "New", "Notes": "", "Key": j["url"].lower()})
    rows.sort(key=lambda r: (-r["Fit"], -(r["Pay min"] or 0)))
    print(f"Remote roles open from Nigeria that fit: {len(rows)}")
    for r in rows[:25]:
        print(f'  {r["Pay (USD/yr)"] or "pay n/a":>18}  fit {r["Fit"]}  {r["Company"]:<14} {r["Title"][:60]}  [{r["Where (remote scope)"][:30]}]')

    path = OUT / f"jobs_{today.isoformat()}.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLUMNS); w.writeheader(); w.writerows(rows)
    print(f"CSV: {path}")
    if a.dry_run:
        return
    env = load_env()
    if env.get("SHEETS_WEBHOOK_URL"):
        for i in range(0, len(rows), 100):          # small batches: the Apps Script times out on big ones
            try:
                sheet_append(env, TAB, COLUMNS, rows[i:i + 100])
            except Exception as e:                  # keys dedupe, so the next run fills any gap
                print(f"Sheet batch {i // 100 + 1} failed ({e}); it will be retried next run")


if __name__ == "__main__":
    main()
