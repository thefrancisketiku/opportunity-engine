"""
Opportunity Finder: scholarships, fellowships, speaking slots, funded travel, memberships, awards and
residency-route changes for Francis. Runs daily on GitHub Actions (or locally).

  1. Takes today's slice of the search pool in config.py (Serper / Google, ~1 credit per query).
  2. Reads every new page (free) and Claude Haiku 5.5 pulls out each real opportunity on it, checks
     eligibility against profile.json and scores fit 0-10.
  3. Code adds country-tier, funding and deadline points -> Score. Expired, fee-charging or ineligible items are dropped.
  4. New rows go to their category's own tab (Scholarships, Fellowships, Speaking, Funded travel, Memberships, Awards, Routes). The sheet is the master: never overwritten.

Usage:
  python finder.py                       (default: 24 searches, $0.15 Claude cap)
  python finder.py --searches 40 --cap 0.30
  python finder.py --category scholarship --searches 30
  python finder.py --dry-run             (no sheet writes; results in output/)
"""
import argparse, datetime as dt, hashlib, json, re
from concurrent.futures import ThreadPoolExecutor
from typing import List, Literal

from pydantic import BaseModel

import config
from common import (HERE, Budget, Claude, SCORER_MODEL, add_lines, domain, load_env, norm_url, page_text,
                    read_lines, save_json, serper, sheet_append, sheet_rows)

SEEN = HERE / "seen_urls.txt"
ROUTES_TAB = config.TABS["route"]
COLUMNS = ["Date found", "Category", "Title", "Organisation", "Country / region", "Tier", "Funding", "Deadline",
           "Days left", "Fit (0-10)", "Score", "Why it fits", "Eligibility", "Watch-outs", "Fee", "Work exp needed",
           "Docs needed", "Official link", "Found on", "Official page?", "Status", "Notes", "Key"]
ROUTE_COLUMNS = ["Date found", "Country", "Route", "What changed", "Why it matters to Francis", "Effective date",
                 "Official link", "Found on", "Status", "Key"]
OFFICIAL_HINTS = re.compile(r"\.(gov|gouv|gc\.ca|edu|ac\.[a-z]{2}|int|un\.org)\b|europa\.eu|daad\.de|"
                            r"university|universit|college|institute|foundation|stiftung|\.org$", re.I)
AGGREGATOR = re.compile(r"opportunitydesk|opportunitiesforafricans|scholarsavenue|afterschoolafrica|scholarshipregion|"
                        r"scholarshipsads|youthop|opportunitiescorners|worldscholarshipforum|mladiinfo|scholars4dev|"
                        r"studyportals|mastersportal|scholarshipdb|fundsforngos|myschoolgist|naijascholars", re.I)


class Opp(BaseModel):
    title: str
    organisation: str
    category: Literal["scholarship", "fellowship", "speaking", "travel", "membership", "award", "route"]
    country_or_region: str
    funding: str                  # "Fully funded", "Partial: EUR 5,000", "Free to join", "Paid membership: GBP 175/yr", ...
    deadline: str                 # YYYY-MM-DD, "rolling", or "" if not stated
    eligibility: str              # key rules in one line
    eligible: bool                # can Francis apply as he is today (or by the deadline)?
    ineligible_reason: str
    application_fee: str          # "" if none
    work_experience_years: float  # 0 if none required
    fit_score: int                # 0-10
    why_it_fits: str              # one line, specific to Francis
    watch_outs: str
    docs_needed: str
    official_url: str             # programme's own page if the text links it, else ""
    route_change: str             # category=route only: what changed
    route_effective: str


class PageResult(BaseModel):
    opportunities: List[Opp]


SYSTEM = """You screen opportunities for one person. Be strict and factual: use ONLY the page text given; never guess
deadlines, amounts or rules. If the page lists many opportunities (a roundup), extract up to 8 that best fit him.
If it is not an opportunity page (news, ads, a forum, a generic guide), return an empty list.

THE PERSON (verified facts, JSON):
{profile}

TODAY: {today}. Target intake/cycle: {year}.

Scoring fit_score 0-10 (10 = must apply):
- Fully funded / free and prestigious, with real status, network or a route to residence -> high.
- Matches his lane: engineering/AI/robotics/tech, media/broadcasting, leadership, marketing/PR, entrepreneurship, policy.
- Speaking: real stages (TEDx, recognised conferences, UN/Commonwealth/youth forums), not pay-to-speak.
- Membership: anything that raises status and gives access to meaningful connections (any field he works in, incl.
  prestigious social clubs). Cost is fine if modest; note it in funding.
- Youth summits/forums/"assemblies" that charge delegates a participation or registration fee (e.g. Youth Global Forum,
  NGLA, Future Diplomats-style events) are pay-to-play: eligible=false unless a fully funded seat is offered (then travel).
- Conferences/forums that fund his place go in category "travel"; calls for speakers go in "speaking".
- Low: paid summits, pay-to-play awards, mass "certificate" programmes, Nigeria-only small local events, scams.
eligible=false ONLY if: age limit excludes a 23-year-old; requires full-time work experience he lacks (he has 0 years
full-time); requires citizenship/residence of another country; deadline already passed; or an entry/application fee to
apply for a scholarship, fellowship, award or speaking slot (pay-to-play). A university's normal application fee is fine.
A short deadline is NOT a reason for eligible=false: keep it and put the urgency in watch_outs.
Membership dues/subscriptions are normal: membership stays eligible; put the dues in application_fee if stated.
application_fee: the exact amount if the page states one, otherwise "" (never "not stated").
category "route": immigration/residency/citizenship rule changes or draws. Fill route_change and route_effective;
fit_score = how much it matters to his country plan."""


def key_for(o):
    base = re.sub(r"[^a-z0-9]+", " ", f"{o.title} {o.organisation}".lower()).split()
    return "opp:" + hashlib.sha1(" ".join(sorted(set(base))).encode()).hexdigest()[:12]


def tier(country):
    c = (country or "").lower()
    for t in sorted(config.TIERS):
        words, pts = config.TIERS[t]
        if any(re.search(rf"\b{re.escape(w)}\b", c) for w in words):
            return t, pts
    return 5, 1.2


def parse_deadline(s, today):
    try:
        d = dt.date.fromisoformat(s[:10])
        return d, (d - today).days
    except (ValueError, TypeError):
        return None, None


def final_score(o, days):
    t, pts = tier(o.country_or_region)
    s = o.fit_score + pts
    f = o.funding.lower()
    if "fully funded" in f or "full scholarship" in f:
        s += 1.5
    elif "free" in f:
        s += 0.8
    if days is not None:
        if days < 7:
            s -= 2            # too close to do well
        elif days <= 45:
            s += 1            # act now
    return t, round(s, 1)


def todays_queries(category, n):
    pool = [q for q in config.QUERIES if not category or q[1] == category]
    if n >= len(pool):
        return pool
    start = (dt.date.today().toordinal() * n) % len(pool)
    return (pool + pool)[start:start + n]


def todays_sites(n):
    pool = config.SITE_QUERIES
    start = (dt.date.today().toordinal() * n) % len(pool)
    return (pool + pool)[start:start + min(n, len(pool))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--searches", type=int, default=24)
    ap.add_argument("--cap", type=float, default=0.15, help="max Claude spend this run, USD")
    ap.add_argument("--pages", type=int, default=45, help="max new pages read per run")
    ap.add_argument("--category", default="", choices=[""] + config.CATEGORIES)
    ap.add_argument("--min-fit", type=int, default=5)
    ap.add_argument("--sites", type=int, default=config.SITES_PER_RUN, help="scholarship websites searched this run")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    env = load_env()
    for k in ("SERPER_API_KEY", "ANTHROPIC_API_KEY"):
        if not env.get(k):
            raise SystemExit(f"Missing {k} (put it in .env.txt locally, or as a GitHub secret)")
    today = dt.date.today()
    profile = (HERE / "profile.json").read_text(encoding="utf-8")
    system = SYSTEM.format(profile=profile, today=today.isoformat(), year=config.Y)

    # 1. search
    sites = todays_sites(a.sites) if a.category in ("", "scholarship") and a.sites else []
    budget = Budget(a.searches + len(sites))
    seen = read_lines(SEEN)
    queries = sites + (todays_queries(a.category, a.searches) if a.searches else [])
    print(f"Opportunity Finder {today} | {len(queries)} searches | cap ${a.cap:.2f}")
    with ThreadPoolExecutor(6) as ex:
        results = list(ex.map(lambda q: (q, serper(q[0], env["SERPER_API_KEY"], budget, tbs=q[2])), queries))
    cands, got = [], set()
    for (q, cat, _), hits in results:
        if q.startswith("site:") and (q, cat, _) in sites:
            hits = hits[:4]            # a few per website, so the general searches keep their share of the pages
        for h in hits:
            u = h.get("link", "")
            n = norm_url(u)
            if not u or n in seen or n in got or any(s in u for s in config.SKIP_DOMAINS) or u.lower().endswith(".pdf"):
                continue
            got.add(n)
            cands.append({"url": u, "norm": n, "cat": cat, "snippet": h.get("snippet", ""), "title": h.get("title", "")})
    cands = cands[:a.pages]
    print(f"{len(cands)} new pages to read ({budget.used} searches used)")

    # 2. read pages (free)
    with ThreadPoolExecutor(8) as ex:
        texts = list(ex.map(lambda c: page_text(c["url"]), cands))

    # existing keys in the sheet (the sheet is the master)
    existing = set()
    if env.get("SHEETS_WEBHOOK_URL"):
        for tab in config.OPP_TABS + [ROUTES_TAB]:
            try:
                rs = sheet_rows(env, tab)
                existing |= {r.get("Key", "").lower() for r in rs}
                if tab == config.TABS["membership"]:
                    existing |= {"org:" + re.sub(r"[^a-z]", "", r.get("Organisation", "").lower())[:40] for r in rs}
            except Exception as e:
                print(f"(couldn't read {tab}: {e})")

    # 3. Claude Haiku screens each page
    claude = Claude(env, a.cap)
    rows, routes, dropped, raw = [], [], {}, []
    for c, text in zip(cands, texts):
        if not claude.can_spend():
            print(f"Spend cap reached (${claude.spent:.3f}); the rest waits for tomorrow.")
            break
        if len(text) < 400:
            text = f"(page unreadable; Google snippet only)\nTITLE: {c['title']}\nSNIPPET: {c['snippet']}"
        prompt = f"Search category: {c['cat']}\nURL: {c['url']}\n\nPAGE TEXT:\n{text}"
        res, why = claude.parse(SCORER_MODEL, system, prompt, PageResult)
        seen.add(c["norm"]); add_lines(SEEN, [c["norm"]])
        if res is None:
            print(f"  skip ({why}): {c['url'][:90]}")
            continue
        for o in res.opportunities:
            raw.append({"url": c["url"], **o.model_dump()})
            k = key_for(o)
            d, days = parse_deadline(o.deadline, today)
            if o.category == "membership":
                mk = "org:" + re.sub(r"[^a-z]", "", o.organisation.lower())[:40]
                if mk in existing:
                    dropped["already in sheet"] = dropped.get("already in sheet", 0) + 1; continue
                existing.add(mk)
            if k in existing:
                dropped["already in sheet"] = dropped.get("already in sheet", 0) + 1; continue
            if d and days < 0:
                dropped["deadline passed"] = dropped.get("deadline passed", 0) + 1; continue
            if not o.eligible:
                print(f"    x ineligible: {o.title[:60]} | {o.ineligible_reason[:140]}")
                dropped["not eligible"] = dropped.get("not eligible", 0) + 1; continue
            fee = o.application_fee.strip()
            if not re.search(r"\d", fee) or re.search(r"not (stated|given|listed|mentioned|specified|shown)|unknown|unclear|no (application |entry )?fee|^(none|free|nil|n/?a)", fee, re.I):
                o.application_fee = ""
            if o.application_fee and o.category != "membership" and not re.search(r"universit|uni-assist|college", o.application_fee + o.organisation, re.I):
                print(f"    x fee: {o.title[:60]} | {o.organisation[:40]} | {o.application_fee[:100]}")
                dropped["application fee"] = dropped.get("application fee", 0) + 1; continue
            if o.fit_score < a.min_fit:
                dropped["low fit"] = dropped.get("low fit", 0) + 1; continue
            existing.add(k)
            link = o.official_url or c["url"]
            official = bool(OFFICIAL_HINTS.search(domain(link))) and not AGGREGATOR.search(link)
            if o.category == "route":
                routes.append({"Date found": today.isoformat(), "Country": o.country_or_region, "Route": o.title,
                               "What changed": o.route_change, "Why it matters to Francis": o.why_it_fits,
                               "Effective date": o.route_effective, "Official link": link, "Found on": c["url"],
                               "Status": "New", "Key": k})
                continue
            t, s = final_score(o, days)
            rows.append({"Date found": today.isoformat(), "Category": o.category, "Title": o.title,
                         "Organisation": o.organisation, "Country / region": o.country_or_region, "Tier": t,
                         "Funding": o.funding, "Deadline": o.deadline or "not stated",
                         "Days left": "" if days is None else days, "Fit (0-10)": o.fit_score, "Score": s,
                         "Why it fits": o.why_it_fits, "Eligibility": o.eligibility, "Watch-outs": o.watch_outs,
                         "Fee": o.application_fee, "Work exp needed": o.work_experience_years or "",
                         "Docs needed": o.docs_needed, "Official link": link, "Found on": c["url"],
                         "Official page?": "Yes" if official else "Check: found on " + domain(c["url"]),
                         "Status": "New", "Notes": "", "Key": k})

    rows.sort(key=lambda r: -r["Score"])
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M")
    save_json(f"run_{stamp}.json", {"rows": rows, "routes": routes, "dropped": dropped, "raw": raw})
    print(f"\nKept {len(rows)} opportunities + {len(routes)} route updates | dropped {dropped} | Claude ${claude.spent:.3f}")
    for r in rows[:15]:
        print(f"  {r['Score']:>5}  [{r['Category']}] {r['Title'][:70]} ({r['Country / region']}) deadline {r['Deadline']}")
    if a.dry_run or not env.get("SHEETS_WEBHOOK_URL"):
        print("Dry run / sheet not connected: saved to output/ only.")
        return
    for cat, tab in config.TABS.items():
        if cat != "route":
            sheet_append(env, tab, COLUMNS, [r for r in rows if r["Category"] == cat])
    other = [r for r in rows if r["Category"] not in config.TABS]
    sheet_append(env, config.TABS["scholarship"] if not other else "Other", COLUMNS, other)
    sheet_append(env, ROUTES_TAB, ROUTE_COLUMNS, routes)


if __name__ == "__main__":
    main()
