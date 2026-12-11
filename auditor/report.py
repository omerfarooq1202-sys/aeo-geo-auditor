"""
report.py: turns check results into reports.

One data structure, three outputs:

    build_report()  ->  a plain dictionary holding everything (the single source of truth)
         |
         +-> print_terminal()  shows it on screen
         +-> save_json()       saves it for computers (and for comparing audits later)
         +-> save_html()       saves it as a web page for people

Because all three read the same dictionary, they can never disagree with each other.
"""

import html                              # built in: makes text safe to put inside a web page
import json
from dataclasses import asdict           # built in: turns a dataclass into a dictionary
from datetime import datetime, timezone
from pathlib import Path
from string import Template              # built in: fills $placeholders in a text file
from urllib.parse import urlparse

from auditor import __version__
from auditor.fetcher import FetchResult, SiteFiles
from auditor.models import (
    CONTENT, FAIL, INFO, PASS, TECHNICAL, VISIBILITY, WARN,
    CheckResult, PageData,
)

PROJECT_ROOT = Path(__file__).parents[1]
REPORTS_DIR = PROJECT_ROOT / "reports"
TEMPLATE_FILE = PROJECT_ROOT / "templates" / "report.html"

CATEGORIES = [TECHNICAL, CONTENT, VISIBILITY]
STATUSES = [FAIL, WARN, PASS, INFO]          # most urgent first
STATUS_LABEL = {PASS: "PASS", WARN: "WARN", FAIL: "FAIL", INFO: "INFO"}

# Things this tool cannot see. Printed in every report so nobody over-trusts it.
LIMITATIONS = [
    "This audit checks one page, as seen by this tool. Websites can show different content to "
    "different visitors, and firewalls can block AI crawlers even when robots.txt allows them.",
    "The tool does not run JavaScript, so it sees the page the way most AI crawlers do, not the way a browser does.",
    "Category B checks are rules of thumb. No AI company has confirmed them as factors in choosing sources.",
    "There is no overall score on purpose: no AI company publishes how it picks sources, "
    "so a single number would be invented.",
]


# ---------------------------------------------------------------------------
# 1. Build the report data
# ---------------------------------------------------------------------------

def build_report(fetch: FetchResult, page: PageData | None, site: SiteFiles | None,
                 results: list[CheckResult]) -> dict:
    """Collect everything about one audit into a plain dictionary."""

    # Count statuses SEPARATELY for each category. Never added together across categories.
    summary = {}
    for category in CATEGORIES:
        in_category = [r for r in results if r.category == category]
        summary[category] = {status: sum(1 for r in in_category if r.status == status) for status in STATUSES}
        summary[category]["total"] = len(in_category)

    return {
        "schema_version": 1,      # the layout of this file; bump it if the layout changes
        "tool": "AEO-GEO-Auditor",
        "tool_version": __version__,
        # ISO 8601 is the international date format, e.g. 2026-12-11T14:30:05+00:00.
        # UTC (world time) avoids confusion between time zones.
        "audited_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "requested_url": fetch.requested_url,
        "final_url": fetch.final_url,
        "facts": collect_facts(fetch, page, site),
        "summary": summary,
        "checks": [asdict(r) for r in results],
        "limitations": LIMITATIONS,
    }


def collect_facts(fetch: FetchResult, page: PageData | None, site: SiteFiles | None) -> list[dict]:
    """The raw facts, as a list of {"label": ..., "value": ...} pairs, in display order."""
    facts = []

    def add(label: str, value) -> None:      # a small function inside a function, used only here
        facts.append({"label": label, "value": str(value)})

    if fetch.error:
        add("Download", f"failed: {fetch.error}")
    else:
        add("Status code", fetch.status_code)
        add("Final URL", fetch.final_url)
        add("Redirects", len(fetch.redirects))
        add("Time taken", f"{fetch.elapsed_seconds} seconds")
        add("Content type", fetch.content_type)
    if page:
        add("Title", page.title or "(missing)")
        add("Meta description", page.meta_description or "(missing)")
        add("Language", page.lang or "(not declared)")
        add("Words (whole page)", f"{page.word_count:,}")
        add("Words (main content)", f"{page.main_word_count:,}")
        add("Headings", len(page.headings))
        add("JSON-LD blocks", len(page.json_ld))
        if page.bot_check:
            add("Bot-check page", f'YES (clue: "{page.bot_check}"); content checks skipped')
    if site:
        add("robots.txt", _describe(site.robots))
        add("Sitemap", _describe(site.sitemap))
        add("llms.txt", _describe(site.llms))
    return facts


def _describe(download: FetchResult) -> str:
    if download.error:
        return f"not downloaded ({download.error})"
    return f"status {download.status_code} at {download.final_url}"


# ---------------------------------------------------------------------------
# 2. Terminal output
# ---------------------------------------------------------------------------

def print_terminal(report: dict) -> None:
    print("--- Facts collected ---")
    for fact in report["facts"]:
        print(f"{fact['label']:<21}: {fact['value']}")   # :<21 pads the label to 21 characters

    print("\n--- Check results ---")
    for category in CATEGORIES:
        checks = [c for c in report["checks"] if c["category"] == category]
        print(f"\n{category}")
        if not checks:
            print("  Not measured in this audit. Add your log with:  --visibility your_log.csv")
            continue
        for check in checks:
            print(f"  [{STATUS_LABEL[check['status']]}] {check['name']}")
            evidence_lines = check["evidence"].split("\n")
            print(f"         Evidence : {evidence_lines[0]}")
            for extra in evidence_lines[1:]:
                print(f"                    - {extra}")
            print(f"         Why      : {check['why_it_matters']}")
            print(f"         Evidence level that this matters: {check['evidence_level']}")

    print("\n--- Summary (a count per category, not a score) ---")
    for category in CATEGORIES:
        counts = report["summary"][category]
        if counts["total"] == 0:
            print(f"  {category}: not measured in this audit")
        else:
            print(f"  {category}: {counts[PASS]} passed, {counts[WARN]} warnings, "
                  f"{counts[FAIL]} failed, {counts[INFO]} info")


# ---------------------------------------------------------------------------
# 3. Saving files
# ---------------------------------------------------------------------------

def report_basename(report: dict) -> str:
    """A file name like "example.com_2026-12-11_143005", from the site and the audit time."""
    host = urlparse(report["final_url"] or report["requested_url"]).netloc or "unknown-site"
    # Keep only characters that are safe in Windows file names.
    host = "".join(ch if ch.isalnum() or ch in ".-" else "_" for ch in host)
    moment = datetime.fromisoformat(report["audited_at"]).astimezone()   # convert to your local time
    return f"{host}_{moment.strftime('%Y-%m-%d_%H%M%S')}"


def save_json(report: dict, folder: Path = REPORTS_DIR) -> Path:
    folder.mkdir(parents=True, exist_ok=True)       # create the folder if it doesn't exist
    path = folder / (report_basename(report) + ".json")
    # indent=2 makes it readable by people; ensure_ascii=False keeps letters like "é" as they are.
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def save_html(report: dict, folder: Path = REPORTS_DIR) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (report_basename(report) + ".html")
    path.write_text(render_html(report), encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# 4. The HTML report
# ---------------------------------------------------------------------------
#
# SECURITY RULE: every piece of text that came from the audited website (titles, evidence,
# URLs...) goes through e() before it's placed in our HTML. A site could put
# <script>...</script> in its title; without e(), opening our report would RUN that code.
# e() turns "<" into "&lt;" and so on, so the browser shows the characters instead of obeying them.

def e(text) -> str:
    """Escape text so it is displayed, never executed."""
    return html.escape(str(text), quote=True)


def render_html(report: dict) -> str:
    template = Template(TEMPLATE_FILE.read_text(encoding="utf-8"))
    site = report["final_url"] or report["requested_url"]
    moment = datetime.fromisoformat(report["audited_at"]).astimezone()
    return template.substitute(
        title=e(f"AEO/GEO audit: {site}"),
        site=e(site),
        audited_at=e(moment.strftime("%d %B %Y, %H:%M")),
        tool_version=e(report["tool_version"]),
        summary=_html_summary(report),
        attention=_html_attention(report),
        facts=_html_facts(report),
        sections=_html_sections(report),
        limitations="".join(f"<li>{e(item)}</li>" for item in report["limitations"]),
    )


def _html_summary(report: dict) -> str:
    rows = []
    for category in CATEGORIES:
        counts = report["summary"][category]
        if counts["total"] == 0:
            cells = '<td colspan="4" class="muted">Not measured in this audit</td>'
        else:
            cells = "".join(f'<td class="num s-{s}">{counts[s]}</td>' for s in STATUSES)
        rows.append(f"<tr><th scope=\"row\">{e(category)}</th>{cells}</tr>")
    head = "".join(f"<th scope=\"col\">{STATUS_LABEL[s]}</th>" for s in STATUSES)
    return f"<table class=\"summary\"><thead><tr><th></th>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>"


def _html_attention(report: dict) -> str:
    """A short list of every FAIL and WARN, linking to the full check below."""
    urgent = [c for c in report["checks"] if c["status"] in (FAIL, WARN)]
    urgent.sort(key=lambda c: STATUSES.index(c["status"]))    # FAIL before WARN
    if not urgent:
        return "<p>No failures or warnings.</p>"
    items = "".join(
        f'<li><span class="badge s-{c["status"]}">{STATUS_LABEL[c["status"]]}</span> '
        f'<a href="#{e(c["check_id"])}">{e(c["name"])}</a></li>'
        for c in urgent
    )
    return f"<ul class=\"attention\">{items}</ul>"


def _html_facts(report: dict) -> str:
    rows = "".join(f"<tr><th scope=\"row\">{e(f['label'])}</th><td>{e(f['value'])}</td></tr>"
                   for f in report["facts"])
    return f"<table class=\"facts\">{rows}</table>"


def _html_sections(report: dict) -> str:
    sections = []
    for category in CATEGORIES:
        checks = [c for c in report["checks"] if c["category"] == category]
        if checks:
            body = "".join(_html_check(c) for c in checks)
        else:
            body = ("<p class=\"muted\">Not measured in this audit. This category shows how often AI engines "
                    "actually mention or cite the site, from answers you record in a log file. "
                    "Run the audit with <code>--visibility your_log.csv</code> to include it.</p>")
        sections.append(f"<section><h2>{e(category)}</h2>{body}</section>")
    return "".join(sections)


def _html_check(check: dict) -> str:
    lines = check["evidence"].split("\n")
    evidence = f"<p>{e(lines[0])}</p>"
    if len(lines) > 1:
        evidence += "<ul>" + "".join(f"<li>{e(line)}</li>" for line in lines[1:]) + "</ul>"
    return f"""
<article class="check" id="{e(check['check_id'])}">
  <div class="check-head">
    <span class="badge s-{check['status']}">{STATUS_LABEL[check['status']]}</span>
    <h3>{e(check['name'])}</h3>
  </div>
  <div class="evidence"><strong>Evidence</strong>{evidence}</div>
  <p class="why"><strong>Why it matters:</strong> {e(check['why_it_matters'])}</p>
  <p class="meta">Evidence level that this matters: <b>{e(check['evidence_level'])}</b> · check id: {e(check['check_id'])}</p>
</article>"""
