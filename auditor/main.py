"""
main.py: the starting point you run from the terminal.

Usage:
    python -m auditor.main example.com
    python -m auditor.main example.com --visibility my_log.csv

Steps: fetch the page -> parse the HTML -> fetch site files -> run the checks
       -> (optionally) read the AI visibility log -> report.
"""

import argparse     # built in: reads options typed after the command, like --visibility
import sys
from pathlib import Path

from auditor.checks import run_all_checks
from auditor.fetcher import fetch_page, fetch_site_files
from auditor.parser import parse_html
from auditor.report import build_report, print_terminal, save_html, save_json
from auditor.visibility import visibility_results


def main() -> None:
    # argparse describes what the command accepts and prints help with: python -m auditor.main --help
    parser = argparse.ArgumentParser(description="Audit a web page for AI answer readiness.")
    parser.add_argument("url", help="the page to audit, e.g. example.com")
    parser.add_argument("--visibility", metavar="LOG.csv",
                        help="your AI visibility log (start from templates/visibility_log.csv)")
    args = parser.parse_args()

    # Check the log file exists BEFORE spending time downloading anything.
    if args.visibility and not Path(args.visibility).exists():
        print(f"Visibility log not found: {args.visibility}")
        sys.exit(1)

    print(f"Auditing {args.url} ...\n")

    # Step 1: fetch the page
    fetch = fetch_page(args.url)

    # Step 2: parse it (only if we actually got an HTML page)
    page = None     # None means "nothing here yet"
    if not fetch.error and "html" in fetch.content_type.lower():
        page = parse_html(fetch.html, fetch.final_url)

    # Step 3: download robots.txt, the sitemap and llms.txt (only if the site answered)
    site = None
    if not fetch.error:
        print("Downloading robots.txt, sitemap and llms.txt ...\n")
        site = fetch_site_files(fetch.final_url)

    # Step 4: run every check (categories A and B)
    results = run_all_checks(fetch, page, site)

    # Step 5: category C, from your recorded AI answers
    if args.visibility:
        results += visibility_results(Path(args.visibility))

    # Step 6: report
    report = build_report(fetch, page, site, results)
    print_terminal(report)

    json_path = save_json(report)
    html_path = save_html(report)
    print("\nSaved:")
    print(f"  Report for people   : {html_path}")
    print(f"  Data for computers  : {json_path}")
    print(f'\nOpen the report with:  start "{html_path}"')


# This line means: only run main() when this file is run directly,
# not when another file imports it.
if __name__ == "__main__":
    main()
