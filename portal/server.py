"""Portal: renders apps.json as a main page of docker apps.

Reads /data/apps.json on every request, so editing the file and
refreshing the page is enough — no container restart needed.

Each entry in apps.json:
    {"name": str, "description": str, "host": str}
"""

import html
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

APPS_FILE = os.environ.get("APPS_FILE", "/data/apps.json")

PAGE_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Docker Apps</title>
<style>
  :root {{
    color-scheme: light dark;
    --bg: #f6f7f9;
    --card: #ffffff;
    --text: #1a1d21;
    --muted: #5c636e;
    --accent: #2563eb;
    --border: #e3e6ea;
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      --bg: #101216;
      --card: #1a1d23;
      --text: #e8eaed;
      --muted: #9aa2ad;
      --accent: #60a5fa;
      --border: #2a2f37;
    }}
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
    background: var(--bg);
    color: var(--text);
  }}
  header {{
    padding: 32px 24px 8px;
    max-width: 960px;
    margin: 0 auto;
  }}
  header h1 {{ margin: 0 0 4px; font-size: 28px; }}
  header p {{ margin: 0; color: var(--muted); }}
  main {{
    max-width: 960px;
    margin: 0 auto;
    padding: 24px;
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
    gap: 16px;
  }}
  .card {{
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 20px;
    display: flex;
    flex-direction: column;
    gap: 8px;
    transition: border-color .15s, transform .15s;
  }}
  .card:hover {{ border-color: var(--accent); transform: translateY(-2px); }}
  .card h2 {{ margin: 0; font-size: 18px; }}
  .card p {{ margin: 0; color: var(--muted); font-size: 14px; line-height: 1.5; flex: 1; }}
  .card a {{
    color: var(--accent);
    font-size: 14px;
    font-weight: 600;
    text-decoration: none;
    word-break: break-all;
  }}
  .card a:hover {{ text-decoration: underline; }}
  .empty {{ color: var(--muted); grid-column: 1 / -1; text-align: center; padding: 48px 0; }}
</style>
</head>
<body>
<header>
  <h1>Docker Apps</h1>
  <p>{count} app{plural} served through Traefik</p>
</header>
<main>
{cards}
</main>
</body>
</html>
"""

CARD_TEMPLATE = """  <div class="card">
    <h2>{name}</h2>
    <p>{description}</p>
    <a href="{host}" target="_blank" rel="noopener">{host}</a>
  </div>"""


def load_apps():
    try:
        with open(APPS_FILE, encoding="utf-8") as f:
            apps = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        return None, str(exc)
    if not isinstance(apps, list):
        return None, "apps.json must be a JSON array"
    return apps, None


def render(apps):
    cards = []
    for app in apps:
        if not isinstance(app, dict):
            continue
        cards.append(
            CARD_TEMPLATE.format(
                name=html.escape(str(app.get("name", "Unnamed"))),
                description=html.escape(str(app.get("description", ""))),
                host=html.escape(str(app.get("host", "#"))),
            )
        )
    count = len(cards)
    return PAGE_TEMPLATE.format(
        count=count,
        plural="" if count == 1 else "s",
        cards="\n".join(cards) if cards else '  <p class="empty">No apps configured. Edit apps.json to add some.</p>',
    )


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in ("/", "/index.html"):
            self.send_error(404)
            return
        apps, error = load_apps()
        if error:
            body = f"<pre>Failed to read {APPS_FILE}: {html.escape(error)}</pre>".encode()
            self.send_response(500)
        else:
            body = render(apps).encode()
            self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass  # keep logs quiet


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "80"))
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()