"""Local review app. Run:  python3 review.py   then open http://127.0.0.1:8000"""
import html
import json
import secrets
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import apply
import crm
import pipeline

FORM_TOKEN = secrets.token_hex(16)  # stops other websites from posting to this app

STYLE = """
:root { --bg:#f6f7f9; --surface:#fff; --text:#17202a; --muted:#5d6b7a; --line:#dde3ea;
  --accent:#1f5fbf; --good:#1d7a46; --bad:#b3362c; --warn-bg:#fff4d6; --on-accent:#fff;
  --s1:4px; --s2:8px; --s3:16px; --s4:24px; --radius:8px; --font:system-ui,sans-serif; }
body { font-family:var(--font); background:var(--bg); color:var(--text); max-width:960px;
  margin:0 auto; padding:var(--s4) var(--s3); }
nav a { margin-right:var(--s3); color:var(--accent); }
.card { background:var(--surface); border:1px solid var(--line); border-radius:var(--radius);
  padding:var(--s3); margin:var(--s3) 0; overflow-x:auto; }
.muted { color:var(--muted); }
.warn { background:var(--warn-bg); padding:var(--s2); border-radius:var(--radius); }
table { border-collapse:collapse; width:100%; margin:var(--s2) 0; }
td, th { border:1px solid var(--line); padding:var(--s1) var(--s2); text-align:left; vertical-align:top; }
button { color:var(--on-accent); border:0; border-radius:var(--radius); padding:var(--s2) var(--s4);
  margin-right:var(--s2); cursor:pointer; }
.ok { background:var(--good); } .no { background:var(--bad); } .undo { background:var(--accent); }
.error { color:var(--bad); font-weight:600; }
"""


def esc(value):
    return html.escape("" if value is None else str(value))


def table(rows, columns):
    head = "".join("<th>%s</th>" % esc(c) for c in columns)
    body = "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % esc(r.get(c)) for c in columns) for r in rows)
    return "<table><tr>%s</tr>%s</table>" % (head, body)


def evidence(p):
    out = ""
    loc = p.get("location")
    if loc:
        out += "<p><b>Website:</b> <a href='%s' target='_blank'>%s</a><br>%s, %s, %s %s<br>%s | %s | administrator %s</p>" % (
            esc(loc["url"]), esc(loc["name"]), esc(loc["street"]), esc(loc["city"]), esc(loc["state"]),
            esc(loc["zip"]), esc(", ".join(loc["care"])), esc(loc["phone"]), esc(loc["administrator"]))
    if p["accounts"]:
        keys = list(p["accounts"][0].keys())
        rows = [{"field": k, **{("record %d" % (i + 1)): a.get(k) for i, a in enumerate(p["accounts"])}} for k in keys]
        out += "<b>CRM now:</b>" + table(rows, ["field"] + ["record %d" % (i + 1) for i in range(len(p["accounts"]))])
    changes = []
    for a in p["actions"]:
        if a["op"] in ("create", "chow_create"):
            changes += [{"where": "NEW account", "field": k, "becomes": v} for k, v in a["fields"].items()]
            if a["op"] == "chow_create":
                changes.append({"where": a["old_id"], "field": "chow_current_account", "becomes": "(the new account id)"})
        else:
            changes += [{"where": a["id"], "field": k, "becomes": v} for k, v in a["fields"].items()]
            if a.get("note"):
                changes.append({"where": a["id"], "field": "note (added)", "becomes": a["note"]})
    return out + "<b>If you approve:</b>" + table(changes, ["where", "field", "becomes"])


def page(view, message=""):
    db = pipeline.connect()
    counts = dict(db.execute("SELECT status, COUNT(*) FROM proposals GROUP BY status"))
    meta = db.execute("SELECT data FROM meta WHERE name = 'last_run'").fetchone()
    rows = db.execute("SELECT key, data, decided FROM proposals WHERE status = ?", (view,)).fetchall()
    db.close()
    summary = json.loads(meta[0]) if meta else {"ran": "never", "locations": 0, "clean": [], "scraped": []}

    out = "<!doctype html><meta charset='utf-8'><title>Bellhaven review</title><style>%s</style>" % STYLE
    out += "<h1>Bellhaven ownership review</h1><p class='muted'>Last run %s, %d website locations</p><nav>" % (
        esc(summary["ran"]), summary["locations"])
    for key, label in [("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected")]:
        out += "<a href='/?view=%s'>%s (%d)</a>" % (key, label, counts.get(key, 0))
    out += "<a href='/?view=clean'>Matched, no change (%d)</a>" % len(summary["clean"])
    out += "<a href='/?view=scraped'>Scraped locations (%d)</a></nav>" % len(summary["scraped"])
    if message:
        out += "<p class='error'>%s</p>" % esc(message)

    if view == "clean":
        return out + table(summary["clean"], ["location", "address", "account", "id"])
    if view == "scraped":
        return out + table(summary["scraped"], ["name", "street", "city", "state", "zip", "care"])

    items = sorted(((k, json.loads(d), when) for k, d, when in rows), key=lambda r: (r[1]["kind"], r[1]["title"]))
    for key, p, when in items:
        out += "<div class='card' id='%s'><div class='muted'>%s | confidence: %s %s</div><h3>%s</h3><p>%s</p>" % (
            esc(key), esc(p["kind"]), esc(p["confidence"]), esc(when or ""), esc(p["title"]), esc(p["why"]))
        if p["caution"]:
            out += "<p class='warn'>%s</p>" % esc(p["caution"])
        out += evidence(p)
        if view == "pending":
            out += ("<form method='post' action='/decide'><input type='hidden' name='key' value='%s'>"
                    "<input type='hidden' name='token' value='%s'>"
                    "<button class='ok' name='choice' value='approve'>Approve</button>"
                    "<button class='no' name='choice' value='reject'>Reject</button></form>") % (esc(key), FORM_TOKEN)
        if view == "rejected":
            out += ("<form method='post' action='/decide'><input type='hidden' name='key' value='%s'>"
                    "<input type='hidden' name='token' value='%s'>"
                    "<button class='undo' name='choice' value='undo'>Undo reject</button></form>") % (esc(key), FORM_TOKEN)
        out += "</div>"
    return out if items else out + "<p>Nothing here.</p>"


def decide(key, choice):
    db = pipeline.connect()
    try:
        if choice == "undo":  # only rejections: a rejection never wrote to the CRM
            with db:
                db.execute("UPDATE proposals SET status = 'pending', decided = NULL "
                           "WHERE key = ? AND status = 'rejected'", (key,))
            return ""
        row = db.execute("SELECT data FROM proposals WHERE key = ? AND status = 'pending'", (key,)).fetchone()
        if not row:
            return "That item was already decided."
        if choice == "approve":
            apply.apply(json.loads(row[0]))  # raises on failure, so the item stays pending
        with db:
            db.execute("UPDATE proposals SET status = ?, decided = ? WHERE key = ?",
                       ("approved" if choice == "approve" else "rejected",
                        datetime.now().strftime("%Y-%m-%d %H:%M"), key))
        return ""
    finally:
        db.close()


class Handler(BaseHTTPRequestHandler):
    def send(self, body):
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        view = parse_qs(urlparse(self.path).query).get("view", ["pending"])[0]
        self.send(page(view))

    def do_POST(self):
        form = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        if form.get("token", [""])[0] != FORM_TOKEN:
            return self.send(page("pending", "Page was out of date. Try again."))
        try:
            message = decide(form["key"][0], form["choice"][0])
        except Exception as error:
            message = "Not saved: %s" % error
        self.send(page("pending", message))

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print("Review app running at http://127.0.0.1:8000  (Ctrl+C to stop)")
    HTTPServer(("127.0.0.1", 8000), Handler).serve_forever()
