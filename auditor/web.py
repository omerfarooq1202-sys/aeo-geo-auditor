"""
web.py: a small web interface for the auditor, running only on your own computer.

Start it with:
    python -m auditor.web
then open http://127.0.0.1:8000 in your browser.

HOW A WEB APP WORKS (in one paragraph)
Your browser sends a REQUEST ("please give me the page at /"), and this program, the SERVER,
sends back a RESPONSE (a web page). Flask's job is to connect each address ("route") to a
Python function: "/" -> home(), "/audit" -> audit(), and so on. A GET request asks for a page;
a POST request sends data, like the filled-in form.

SAFETY MEASURES
1. It only listens on 127.0.0.1 ("this computer"), so nobody else on your network can use it,
   and it refuses requests that don't name this computer as the host.
2. Every form carries a secret token (CSRF token). Without it, another website you visit could
   secretly submit a form to this app. The app rejects any form that lacks the right token.
3. Uploads are limited to 1 MB and must be .csv files; they're deleted right after the audit.
4. Templates escape everything automatically, so text from audited sites is shown, never run.
"""

import json
import re
import secrets          # built in: makes unguessable random tokens
import tempfile         # built in: safe temporary files
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from flask import Flask, abort, redirect, render_template, request, send_from_directory, session, url_for

from auditor import __version__
from auditor.audit import run_audit
from auditor.models import FAIL, INFO, PASS, WARN
from auditor.report import CATEGORIES, PROJECT_ROOT, REPORTS_DIR

HOST = "127.0.0.1"
PORT = 8000
ALLOWED_HOSTNAMES = {"127.0.0.1", "localhost"}
MAX_UPLOAD_BYTES = 1 * 1024 * 1024            # 1 MB is plenty for a CSV log
REPORT_NAME = re.compile(r"^[A-Za-z0-9._-]+\.(html|json)$")   # the only file names we'll serve

app = Flask(__name__, template_folder=str(PROJECT_ROOT / "templates" / "web"))
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES
app.config["REPORTS_DIR"] = REPORTS_DIR
# The secret key signs the browser's session cookie. A new random one each time the app starts is fine:
# it only means an open form must be reloaded after a restart.
app.secret_key = secrets.token_hex(32)


# ---------------------------------------------------------------------------
# Safety checks that run before every request
# ---------------------------------------------------------------------------

@app.before_request
def only_this_computer():
    """Refuse requests addressed to any other host name (protects against "DNS rebinding" tricks)."""
    hostname = request.host.split(":")[0]
    if hostname not in ALLOWED_HOSTNAMES:
        abort(400)


def csrf_token() -> str:
    """The secret token for this browser session, created the first time it's needed."""
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def check_csrf() -> None:
    sent = request.form.get("csrf", "")
    # compare_digest compares in constant time, so the token can't be guessed by timing the answer.
    if not sent or not secrets.compare_digest(sent, session.get("csrf", "")):
        abort(400, "This form has expired. Please reload the page and try again.")


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------

@app.get("/")
def home():
    return render_home()


@app.post("/audit")
def audit():
    check_csrf()

    url, problem = clean_url(request.form.get("url", ""))
    if problem:
        return render_home(error=problem, url=request.form.get("url", "")), 400

    upload = request.files.get("visibility")
    log_path = None
    try:
        if upload and upload.filename:
            if not upload.filename.lower().endswith(".csv"):
                return render_home(error="The visibility log must be a .csv file.", url=url), 400
            # Save the upload to a temporary file with a name WE choose (never the uploaded name).
            handle, temp_name = tempfile.mkstemp(suffix=".csv")
            with open(handle, "wb") as file:
                file.write(upload.read())
            log_path = Path(temp_name)

        # progress=... does nothing here: the browser simply waits for the finished report.
        outcome = run_audit(url, log_path, reports_dir=app.config["REPORTS_DIR"], progress=lambda *_: None)
    finally:
        if log_path:
            log_path.unlink(missing_ok=True)      # always delete the temporary upload

    return redirect(url_for("view_report", name=outcome.html_path.name))


@app.get("/reports/<name>")
def view_report(name: str):
    """Show a saved report. Only plain file names inside the reports folder are allowed."""
    if not REPORT_NAME.match(name):
        abort(404)
    folder = Path(app.config["REPORTS_DIR"])
    if not (folder / name).is_file():
        abort(404)
    if name.endswith(".json"):
        return send_from_directory(folder, name, mimetype="application/json")

    # Add a "back" link to the top of the saved report when it's viewed through the app.
    page = (folder / name).read_text(encoding="utf-8")
    back = '<p><a href="/" style="color:inherit">&larr; Back to the auditor</a></p>'
    return page.replace("<main>", "<main>" + back, 1)


@app.errorhandler(413)
def upload_too_large(_error):
    return render_home(error=f"That file is too large. The limit is {MAX_UPLOAD_BYTES // (1024 * 1024)} MB."), 413


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def render_home(error: str = "", url: str = ""):
    return render_template("index.html", audits=past_audits(), error=error, url=url,
                           csrf=csrf_token(), categories=CATEGORIES, version=__version__,
                           PASS=PASS, WARN=WARN, FAIL=FAIL, INFO=INFO)


def clean_url(raw: str) -> tuple[str, str]:
    """Return (url, "") if the address looks usable, or ("", reason) if not."""
    url = raw.strip()
    if not url:
        return "", "Please type a website address, for example example.com"
    if len(url) > 2000 or any(ch.isspace() for ch in url):
        return "", "That doesn't look like a website address (it is too long or contains spaces)."
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    host = urlparse(url).hostname or ""        # e.g. "example.com"
    looks_like_a_site = "." in host or host == "localhost"
    if not looks_like_a_site:
        return "", "That doesn't look like a website address. Try something like example.com"
    return url, ""


def past_audits(limit: int = 50) -> list[dict]:
    """Read the saved JSON reports, newest first. Files that can't be read are skipped."""
    folder = Path(app.config["REPORTS_DIR"])
    audits = []
    for path in folder.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            moment = datetime.fromisoformat(data["audited_at"]).astimezone()
        except (OSError, ValueError, KeyError):
            continue
        html_name = path.with_suffix(".html").name
        audits.append({
            "site": data.get("final_url") or data.get("requested_url", "?"),
            "when": moment,
            "when_text": moment.strftime("%d %b %Y, %H:%M"),
            "summary": data.get("summary", {}),
            "html": html_name if (folder / html_name).exists() else "",
            "json": path.name,
        })
    audits.sort(key=lambda a: a["when"], reverse=True)
    return audits[:limit]


def main() -> None:
    print(f"\nAEO/GEO Auditor web interface v{__version__}")
    print(f"Open this address in your browser:  http://{HOST}:{PORT}")
    print("Only this computer can reach it. Press Ctrl+C here to stop.\n")
    # debug=False: debug mode lets anyone who can reach the page run code, so it stays off.
    app.run(host=HOST, port=PORT, debug=False)


if __name__ == "__main__":
    main()
