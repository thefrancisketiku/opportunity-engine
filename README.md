# Opportunity Engine

Finds and ranks scholarships, fellowships, speaking slots, funded travel, memberships, awards and changes to residency routes for Francis. It drafts the applications he picks, and sends a daily digest.

It runs every weekday on GitHub Actions, so the laptop can be off. The Google Sheet "Opportunity Engine - Master" is the master record.

| File | Job |
|---|---|
| `finder.py` | Serper search (a rotating slice of `config.py`), then reads each page, then Claude Haiku 5.5 extracts, checks eligibility and scores, then writes to the sheet |
| `drafter.py` | For rows with Status = Go, Claude Opus 5.5 writes the checklist, essays and a coordinator email into the Drafts tab |
| `digest.py` | Zoho email covering deadlines in the next 21 days, the best new finds and route changes |
| `profile.json` | Verified facts, country order and lanes. Only verified facts go here |
| `answer_bank.md` | Reusable essay building blocks |
| `config.py` | Search pool, country tiers, skip list |
| `sheet_webhook.gs` | The sheet connection (Apps Script web app) |

## Run locally
```
cd C:\dev\opportunity-engine
python finder.py --dry-run
python finder.py --searches 40 --cap 0.30
python drafter.py --key opp:xxxx
python digest.py
```
Keys go in `.env.txt` (never committed): SERPER_API_KEY, ANTHROPIC_API_KEY, SHEETS_WEBHOOK_URL, SHEETS_TOKEN, SMTP_USER, SMTP_PASS, ALERT_TO, SHEET_LINK.

## Cost
- About 24 Serper credits a day.
- Haiku is capped at $0.15 a run and usually costs about $0.03–0.05.
- Opus drafts cost about $0.10–0.30 per pack, capped at $0.60 a run.
- On $5 of API credit, that's about 2–3 months of daily finding plus a handful of drafts.
