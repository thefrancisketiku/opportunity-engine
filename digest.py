"""Daily digest email: today's best new finds + every live deadline in the next 21 days. Sent from Zoho to ALERT_TO."""
import datetime as dt, html, smtplib, ssl
from email.mime.text import MIMEText

from common import load_env, sheet_rows

ACTIVE = {"new", "shortlist", "go", "drafted"}


def num(x, default=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def main():
    env = load_env()
    today = dt.date.today()
    rows = sheet_rows(env, "Opportunities")
    routes = [r for r in sheet_rows(env, "Routes") if r.get("Date found") == today.isoformat()]
    new = sorted([r for r in rows if r.get("Date found") == today.isoformat()], key=lambda r: -num(r.get("Score")))[:10]
    soon = []
    for r in rows:
        try:
            d = dt.date.fromisoformat(r.get("Deadline", "")[:10])
        except ValueError:
            continue
        if 0 <= (d - today).days <= 21 and r.get("Status", "").strip().lower() in ACTIVE:
            soon.append(((d - today).days, r))
    soon.sort(key=lambda x: x[0])
    if not new and not soon and not routes:
        print("Nothing to report today."); return

    def li(r, extra=""):
        return (f'<li><b>{html.escape(r["Title"])}</b> ({html.escape(r.get("Category", ""))}, {html.escape(r.get("Country / region", ""))})'
                f' {extra}<br>{html.escape(r.get("Funding", ""))} · deadline {html.escape(r.get("Deadline", ""))} · score {r.get("Score", "")}'
                f'<br><i>{html.escape(r.get("Why it fits", ""))}</i> · <a href="{r.get("Official link", "")}">link</a></li>')

    body = "<p>Set Status to <b>Go</b> on anything you want drafted. Claude does the rest.</p>"
    if soon:
        body += "<h3>⏰ Deadlines in the next 21 days</h3><ul>" + "".join(li(r, f"<b>{d} days left · {r.get('Status')}</b>") for d, r in soon) + "</ul>"
    if new:
        body += f"<h3>✨ Best new finds today ({len(new)})</h3><ul>" + "".join(li(r) for r in new) + "</ul>"
    if routes:
        body += "<h3>🛂 Route changes</h3><ul>" + "".join(
            f'<li><b>{html.escape(r["Country"])}: {html.escape(r["Route"])}</b>: {html.escape(r["What changed"])} '
            f'<a href="{r["Official link"]}">link</a></li>' for r in routes) + "</ul>"
    if env.get("SHEET_LINK"):
        body += f'<p><a href="{env["SHEET_LINK"]}">Open the Opportunity Engine sheet</a></p>'

    msg = MIMEText(body, "html", "utf-8")
    msg["Subject"] = f"Opportunities {today:%a %d %b}: {len(new)} new, {len(soon)} deadlines soon"
    msg["From"], msg["To"] = env["SMTP_USER"], env.get("ALERT_TO") or env["SMTP_USER"]
    with smtplib.SMTP_SSL("smtppro.zoho.com", 465, context=ssl.create_default_context()) as s:
        s.login(env["SMTP_USER"], env["SMTP_PASS"])
        s.send_message(msg)
    print(f"Digest sent to {msg['To']}")


if __name__ == "__main__":
    main()
