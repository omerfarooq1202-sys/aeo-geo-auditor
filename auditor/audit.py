"""
audit.py: runs one complete audit. Used by BOTH the terminal command (main.py) and the web page (web.py),
so the two can never do different things.

    fetch the page -> parse it -> fetch site files -> run the checks
    -> (optionally) read the AI visibility log -> build the report -> save HTML + JSON
"""

from dataclasses import dataclass
from pathlib import Path

from auditor.checks import run_all_checks
from auditor.fetcher import fetch_page, fetch_site_files
from auditor.parser import parse_html
from auditor.report import REPORTS_DIR, build_report, save_html, save_json
from auditor.visibility import visibility_results


@dataclass
class AuditOutcome:
    report: dict        # everything about the audit (see report.build_report)
    html_path: Path     # the saved report for people
    json_path: Path     # the saved data for computers


def run_audit(url: str, visibility_log: Path | None = None, reports_dir: Path = REPORTS_DIR,
              progress=print) -> AuditOutcome:
    """
    Audit one URL and save the reports.
    `progress` is a function used to show progress messages. The terminal passes print;
    the web page passes a function that does nothing, because the browser just waits.
    """
    progress(f"Auditing {url} ...\n")
    fetch = fetch_page(url)

    page = None
    if not fetch.error and "html" in fetch.content_type.lower():
        page = parse_html(fetch.html, fetch.final_url)

    site = None
    if not fetch.error:
        progress("Downloading robots.txt, sitemap and llms.txt ...\n")
        site = fetch_site_files(fetch.final_url)

    results = run_all_checks(fetch, page, site)
    if visibility_log:
        results += visibility_results(visibility_log)

    report = build_report(fetch, page, site, results)
    return AuditOutcome(report=report,
                        html_path=save_html(report, reports_dir),
                        json_path=save_json(report, reports_dir))
