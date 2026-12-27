"""Portal: renders the main page of docker apps.

Two sources, merged by host (apps.json wins on duplicates):

1. apps.json (manual) — mounted at /data/apps.json, re-read on every request:
       {"name": str, "description": str, "host": str}

2. Docker provider scan (automatic) — queries the Docker socket for running
   containers labelled `traefik.enable=true` and extracts:
       host        from traefik.http.routers.*.rule  -> Host(`...`)
       name        from label `app.name`  (fallback: container name)
       description from label `app.description`

If the Docker socket is unavailable (e.g. running the portal outside of
Docker), the scan is skipped and only apps.json is shown.
"""

import html
import json
import os
import re
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

APPS_FILE = os.environ.get("APPS_FILE", "/data/apps.json")
DOCKER_SOCKET = os.environ.get("DOCKER_SOCKET", "/var/run/docker.sock")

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
    --tag: #eef2ff;
    --tag-text: #4338ca;
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      --bg: #101216;
      --card: #1a1d23;
      --text: #e8eaed;
      --muted: #9aa2ad;
      --accent: #60a5fa;
      --border: #2a2f37;
      --tag: #1e2447;
      --tag-text: #a5b4fc;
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
  .card h2 {{ margin: 0; font-size: 18px; display: flex; align-items: center; gap: 8px; }}
  .tag {{
    font-size: 11px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: .04em;
    color: var(--tag-text);
    background: var(--tag);
    border-radius: 999px;
    padding: 2px 8px;
  }}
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
  .notice {{
    max-width: 960px;
    margin: 0 auto;
    padding: 0 24px;
    color: var(--muted);
    font-size: 13px;
  }}
</style>
</head>
<body>
<header>
  <h1>Docker Apps</h1>
  <p>{count} app{plural} served through Traefik</p>
</header>
{notice}
<main>
{cards}
</main>
</body>
</html>
"""

CARD_TEMPLATE = """  <div class="card">
    <h2>{name}{tag}</h2>
    <p>{description}</p>
    <a href="{host}" target="_blank" rel="noopener">{host}</a>
  </div>"""

TAG_TEMPLATE = ' <span class="tag">{origin}</span>'


# --- Docker socket client (stdlib only, Unix socket HTTP) ---

def docker_get(path, timeout=5):
    """Minimal HTTP GET against the Docker Engine API over a Unix socket."""
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect(DOCKER_SOCKET)
        sock.sendall(
            f"GET {path} HTTP/1.1\r\nHost: docker\r\nAccept: application/json\r\nConnection: close\r\n\r\n".encode()
        )
        chunks = []
        while True:
            data = sock.recv(65536)
            if not data:
                break
            chunks.append(data)
    finally:
        sock.close()
    raw = b"".join(chunks)
    head, _, body = raw.partition(b"\r\n\r\n")
    headers = head.decode("latin-1").lower()
    if "transfer-encoding: chunked" in headers:
        return _decode_chunked(body)
    return body


def _decode_chunked(body):
    out = bytearray()
    i = 0
    while i < len(body):
        j = body.find(b"\r\n", i)
        if j == -1:
            break
        try:
            size = int(body[i:j].split(b";")[0], 16)
        except ValueError:
            break
        if size == 0:
            break
        out += body[j + 2 : j + 2 + size]
        i = j + 2 + size + 2
    return bytes(out)


HOST_RULE_RE = re.compile(r"Host\(`([^`]+)`\)")


def scan_docker():
    """Find running containers exposed through Traefik's Docker provider."""
    apps = []
    if not hasattr(socket, "AF_UNIX"):
        return apps  # platform without Unix sockets — skip the scan
    try:
        containers = json.loads(docker_get("/containers/json"))
    except (OSError, ValueError, AttributeError):
        return apps  # socket unavailable or unreadable — skip silently
    if not isinstance(containers, list):
        return apps
    for c in containers:
        labels = c.get("Labels") or {}
        if str(labels.get("traefik.enable", "")).lower() != "true":
            continue
        host = None
        for key, rule in labels.items():
            if key.startswith("traefik.http.routers.") and key.endswith(".rule"):
                m = HOST_RULE_RE.search(str(rule))
                if m:
                    host = m.group(1)
                    break
        if not host:
            continue
        names = c.get("Names") or []
        default_name = names[0].lstrip("/") if names else "Unnamed"
        apps.append(
            {
                "name": str(labels.get("app.name") or default_name),
                "description": str(labels.get("app.description", "")),
                "host": f"http://{host}",
                "origin": "auto",
            }
        )
    return apps


def load_manual_apps():
    try:
        with open(APPS_FILE, encoding="utf-8") as f:
            apps = json.load(f)
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(apps, list):
        return []
    result = []
    for app in apps:
        if isinstance(app, dict):
            entry = dict(app)
            entry.setdefault("origin", "manual")
            result.append(entry)
    return result


def merge_apps(manual, discovered):
    """Merge by host; manual entries win over auto-discovered ones."""
    merged = {}
    for app in discovered + manual:
        host = str(app.get("host", ""))
        if host:
            merged[host] = app
    return sorted(merged.values(), key=lambda a: str(a.get("name", "")).lower())


def render(apps, notice=""):
    cards = []
    for app in apps:
        origin = app.get("origin", "")
        tag = TAG_TEMPLATE.format(origin=html.escape(origin)) if origin in ("auto", "manual") else ""
        cards.append(
            CARD_TEMPLATE.format(
                name=html.escape(str(app.get("name", "Unnamed"))),
                tag=tag,
                description=html.escape(str(app.get("description", ""))),
                host=html.escape(str(app.get("host", "#"))),
            )
        )
    count = len(cards)
    return PAGE_TEMPLATE.format(
        count=count,
        plural="" if count == 1 else "s",
        notice=f'<p class="notice">{html.escape(notice)}</p>' if notice else "",
        cards="\n".join(cards) if cards else '  <p class="empty">No apps found. Add entries to apps.json or label a container with traefik.enable=true.</p>',
    )


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in ("/", "/index.html"):
            self.send_error(404)
            return
        manual = load_manual_apps()
        discovered = scan_docker()
        notice = ""
        if not discovered and not os.path.exists(DOCKER_SOCKET):
            notice = "Docker socket not available — showing apps.json only."
        apps = merge_apps(manual, discovered)
        body = render(apps, notice).encode()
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