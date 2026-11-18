"""Shared helpers: keys, Google Sheet webhook, Serper, page reading, Claude with a spend cap."""
import html, json, os, re, sys, time
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import requests

HERE = Path(__file__).resolve().parent
OUT = HERE / "output"
OUT.mkdir(exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"}
KEYS = ("SERPER_API_KEY", "ANTHROPIC_API_KEY", "SHEETS_WEBHOOK_URL", "SHEETS_TOKEN", "SMTP_USER", "SMTP_PASS", "ALERT_TO", "SHEET_LINK")

# $ per 1M tokens (input, output) - Claude API, Nov 2026
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-opus-5-5": (4.00, 20.00)}
SCORER_MODEL, WRITER_MODEL = "claude-haiku-5-5", "claude-opus-5-5"

sys.stdout.reconfigure(errors="replace", line_buffering=True)


def load_env():
    env = {}
    for name in (".env", ".env.txt"):
        p = HERE / name
        if p.exists():
            for line in p.read_text(encoding="utf-8-sig").splitlines():
                if "=" in line and not line.strip().startswith("#"):
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip().strip('"')
    # .env.txt wins locally; on GitHub Actions (no file) the secrets come in as env vars.
    env.update({k: v for k, v in os.environ.items() if k in KEYS and v and not env.get(k)})
    return env


def read_lines(path):
    return {l.strip().lower() for l in path.read_text(encoding="utf-8").splitlines() if l.strip()} if path.exists() else set()


def add_lines(path, items):
    if items:
        with open(path, "a", encoding="utf-8") as f:
            f.write("".join(i + "\n" for i in sorted(items)))


def norm_url(u):
    p = urlparse(u.strip())
    q = "&".join(x for x in p.query.split("&") if x and not x.lower().startswith(("utm_", "fbclid", "gclid")))
    return urlunparse((p.scheme.lower() or "https", p.netloc.lower().removeprefix("www."), p.path.rstrip("/"), "", q, "")).lower()


def domain(u):
    return urlparse(u if "//" in u else "https://" + u).netloc.lower().removeprefix("www.")


# ---------- Google Sheet (Apps Script web app, same pattern as the lead finder) ----------
def sheet_call(env, payload, tries=5):
    url = env.get("SHEETS_WEBHOOK_URL")
    if not url:
        raise RuntimeError("SHEETS_WEBHOOK_URL not set")
    payload = {"token": env.get("SHEETS_TOKEN"), **payload}
    r = requests.post(url, json=payload, timeout=180, allow_redirects=False)
    loc = r.headers.get("Location")
    if not loc:
        return r.json()
    for attempt in range(tries):
        try:
            g = requests.get(loc, timeout=120)
            if g.text.lstrip().startswith("{"):
                return g.json()
        except requests.RequestException:
            pass
        time.sleep(5 * (attempt + 1))
    raise RuntimeError("no reply from the sheet (the write may still have worked)")


def sheet_rows(env, tab):
    v = sheet_call(env, {"action": "read", "tab": tab}).get("values") or []
    if not v or not any(v[0]):
        return []
    return [dict(zip(v[0], r)) for r in v[1:] if any(str(x).strip() for x in r)]


def sheet_append(env, tab, cols, rows):
    if not rows:
        return True
    res = sheet_call(env, {"action": "append", "tab": tab, "header": cols,
                           "rows": [[html.unescape(str(r.get(c, ""))) for c in cols] for r in rows]})
    print(f"Sheet append ({tab}, {len(rows)} rows): {'ok' if res.get('ok') else 'FAILED ' + str(res)[:200]}")
    return bool(res.get("ok"))


def sheet_update(env, tab, updates):
    """updates = [{"key": ..., "fields": {...}}]"""
    if updates:
        return sheet_call(env, {"action": "update", "tab": tab, "updates": updates})


# ---------- Serper ----------
class Budget:
    def __init__(self, n): self.left, self.used = n, 0
    def take(self):
        if self.left <= 0:
            return False
        self.left -= 1; self.used += 1
        return True


def serper(q, key, budget, tbs="", num=10, gl="ng"):
    if not budget.take():
        return []
    body = {"q": q, "num": num, "gl": gl}
    if tbs:
        body["tbs"] = tbs
    for attempt in range(3):
        try:
            r = requests.post("https://google.serper.dev/search", timeout=30, json=body,
                              headers={"X-API-KEY": key, "Content-Type": "application/json"})
            if r.status_code == 200:
                return r.json().get("organic") or []
        except requests.RequestException:
            pass
        time.sleep(4 * (attempt + 1))
    return []


# ---------- page reading ----------
TAG = re.compile(r"<(script|style|noscript|svg|nav|footer|header)[\s\S]*?</\1>", re.I)


def page_text(url, limit=24000):
    """Visible text of a page, cut to `limit` characters (~6k tokens) to keep scoring cheap.
    Returns "" for PDFs, errors and non-HTML."""
    try:
        r = requests.get(url, headers=UA, timeout=25, allow_redirects=True)
        if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
            return ""
        t = TAG.sub(" ", r.text)
        t = re.sub(r"<br\s*/?>|</p>|</li>|</h\d>|</tr>", "\n", t, flags=re.I)
        t = html.unescape(re.sub(r"<[^>]+>", " ", t))
        t = re.sub(r"[ \t\r\f\v]+", " ", t)
        t = re.sub(r"\n\s*\n+", "\n", t).strip()
        return t[:limit]
    except requests.RequestException:
        return ""


# ---------- Claude with a hard spend cap ----------
class Claude:
    def __init__(self, env, cap_usd):
        import anthropic
        self.client = anthropic.Anthropic(api_key=env.get("ANTHROPIC_API_KEY"), timeout=120, max_retries=2)
        self.cap, self.spent = cap_usd, 0.0

    def can_spend(self):
        return self.spent < self.cap

    def _bill(self, model, usage):
        pin, pout = PRICES.get(model, PRICES[WRITER_MODEL])
        self.spent += (usage.input_tokens * pin + usage.output_tokens * pout) / 1e6

    def parse(self, model, system, prompt, schema, max_tokens=8000, effort="low"):
        """Structured output validated against a Pydantic model. Returns (parsed or None, stop_reason)."""
        import anthropic
        try:
            r = self.client.messages.parse(model=model, max_tokens=max_tokens, system=system,
                                           output_config={"effort": effort},
                                           messages=[{"role": "user", "content": prompt}], output_format=schema)
        except anthropic.RateLimitError:
            time.sleep(30); return None, "rate_limited"
        except anthropic.APIStatusError as e:
            print(f"  Claude error {e.status_code}: {str(e)[:160]}"); return None, "error"
        except anthropic.APIConnectionError:
            return None, "connection"
        self._bill(model, r.usage)
        if r.stop_reason == "refusal":
            return None, "refusal"
        return r.parsed_output, r.stop_reason

    def write(self, model, system, prompt, max_tokens=16000, effort="medium"):
        import anthropic
        try:
            # server-side fallback: if Opus declines on a safety false positive, the API re-runs on a fallback model
            with self.client.beta.messages.stream(model=model, max_tokens=max_tokens, system=system,
                                                  output_config={"effort": effort},
                                                  betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                                                  messages=[{"role": "user", "content": prompt}]) as s:
                r = s.get_final_message()
        except anthropic.APIStatusError as e:
            print(f"  Claude error {e.status_code}: {str(e)[:160]}"); return ""
        except anthropic.APIConnectionError:
            return ""
        self._bill(model, r.usage)
        if r.stop_reason == "refusal":
            return ""
        return "".join(b.text for b in r.content if b.type == "text")


def save_json(name, obj):
    (OUT / name).write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")


def all_opp_rows(env):
    """Every row on every category tab, each tagged with its tab name in "_tab"."""
    import config
    out = []
    for tab in config.OPP_TABS:
        try:
            out += [{**r, "_tab": tab} for r in sheet_rows(env, tab)]
        except Exception as e:
            print(f"(couldn't read {tab}: {e})")
    return out
