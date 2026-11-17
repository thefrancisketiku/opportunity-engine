# Two one-time steps (about 5 minutes)

## 1. Your Claude API key
1. Open console.anthropic.com → API keys → **Create key** (name it `opportunity-engine`).
2. Copy it (it starts `sk-ant-api…`).
3. Open `C:\dev\opportunity-engine\.env.txt` in Notepad and paste it after `ANTHROPIC_API_KEY=`. Save.
4. Tell Claude "key added". Claude stores it as a GitHub secret and runs the first live search.

## 2. Connect the sheet (or connect Claude in Chrome and Claude does this part)
1. Open the sheet: https://docs.google.com/spreadsheets/d/1zLR__N0DZX26-nSY02RVVxCFUSR6cGXvAlME5E-Ara0/edit
2. **Extensions → Apps Script**. Delete everything in the editor and paste all of `C:\dev\opportunity-engine\sheet_webhook.gs`. Click Save 💾.
3. **Deploy → New deployment** → ⚙️ → **Web app**. Execute as: **Me**. Who has access: **Anyone**. Click **Deploy**.
4. **Authorize access** → your account → **Advanced** → **Go to … (unsafe)** → **Allow**. ("Unsafe" just means you wrote the script yourself.)
5. Copy the **Web app URL** (it ends in `/exec`) and tell Claude "sheet URL: <paste>".
