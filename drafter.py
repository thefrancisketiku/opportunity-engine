"""
Drafter: for every row on any category tab Francis (or Claude's weekly review) sets to Status = "Go", Claude Opus 5.5
writes the application pack from the official page + profile.json + answer_bank.md:
  - what the application asks for (fields, essays, word limits, documents) as a checklist
  - a draft of every essay/answer, within word limits
  - a short email to the programme coordinator (only where a named contact exists)
The pack goes to the "Drafts" tab + output/drafts/<key>.md, and the row's Status becomes "Drafted".
Francis reviews, then Claude fills the portal in a session and Francis clicks Submit.

  python drafter.py            (max 3 packs per run, $1.00 cap)
  python drafter.py --key opp:abc123 --cap 0.5
"""
import argparse, datetime as dt

from common import all_opp_rows, HERE, OUT, Claude, WRITER_MODEL, load_env, page_text, sheet_append, sheet_rows, sheet_update

DRAFT_DIR = OUT / "drafts"
DRAFT_COLUMNS = ["Date", "Tab", "Key", "Title", "Deadline", "Official link", "Checklist", "Draft", "Status"]

SYSTEM = """You write applications for Francis Ketiku. Rules:
- Use ONLY facts from the profile and answer bank. Never invent numbers, roles, awards, clients or results.
  If an answer needs a fact we don't have, write [FRANCIS: add X] in its place.
- Faith-based roles stay out. Student Union size is 7,000+.
- Voice: confident, specific, warm, plain English; show impact with concrete numbers from the profile. No clichés
  ("ever since I was a child", "passionate about"). Respect every word limit exactly.
- Tie his mix (mechatronics + AI + media + leadership) to the programme's own stated goals.
Output in Markdown with these sections:
## Checklist  (every field, essay, document and date the application asks for, as - [ ] items; mark items the page doesn't state as "confirm on portal")
## Drafts  (one ### per essay/question, with the word limit in brackets and the word count after)
## Coordinator email  (only if a named contact/email is on the page; under 120 words, asks one smart question)
## Risks  (anything that could disqualify him or that he must verify)"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=3)
    ap.add_argument("--cap", type=float, default=1.00)
    ap.add_argument("--key", default="")
    a = ap.parse_args()
    env = load_env()
    rows = all_opp_rows(env)
    todo = [r for r in rows if (r.get("Key") == a.key if a.key else r.get("Status", "").strip().lower() == "go")][:a.max]
    if not todo:
        print("Nothing set to Go."); return
    profile = (HERE / "profile.json").read_text(encoding="utf-8")
    bank_p = HERE / "answer_bank.md"
    bank = bank_p.read_text(encoding="utf-8") if bank_p.exists() else ""
    claude = Claude(env, a.cap)
    DRAFT_DIR.mkdir(exist_ok=True)
    out, ups = [], []
    for r in todo:
        if not claude.can_spend():
            print("Spend cap reached."); break
        page = page_text(r["Official link"], limit=60000) or "(official page unreadable: draft from the row only and flag it)"
        prompt = (f"OPPORTUNITY ROW:\n{r}\n\nOFFICIAL PAGE TEXT:\n{page}\n\nPROFILE:\n{profile}\n\nANSWER BANK:\n{bank}\n\n"
                  "Write the application pack.")
        md = claude.write(WRITER_MODEL, SYSTEM, prompt, effort="high")
        if not md:
            print(f"  failed: {r['Title']}"); continue
        (DRAFT_DIR / f"{r['Key'].replace(':', '_')}.md").write_text(f"# {r['Title']}\n{r['Official link']}\n\n{md}", encoding="utf-8")
        check, _, rest = md.partition("## Drafts")
        out.append({"Date": dt.date.today().isoformat(), "Key": r["Key"], "Title": r["Title"], "Deadline": r["Deadline"],
                    "Official link": r["Official link"], "Checklist": check.strip()[:45000],
                    "Draft": ("## Drafts" + rest)[:45000], "Status": "Review", "Tab": r["_tab"]})
        ups.append((r["_tab"], {"key": r["Key"], "fields": {"Status": "Drafted"}}))
        print(f"  drafted: {r['Title']}  (spent ${claude.spent:.2f})")
    sheet_append(env, "Drafts", DRAFT_COLUMNS, out)
    for tab in {t for t, _ in ups}:
        sheet_update(env, tab, [u for t, u in ups if t == tab])


if __name__ == "__main__":
    main()
