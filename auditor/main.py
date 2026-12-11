"""
main.py: the starting point you run from the terminal.

Usage:
    python -m auditor.main example.com
    python -m auditor.main example.com --visibility my_log.csv

The audit itself lives in audit.py, shared with the web interface (web.py).
"""

import argparse     # built in: reads options typed after the command, like --visibility
import sys
from pathlib import Path

from auditor.audit import run_audit
from auditor.report import print_terminal


def main() -> None:
    # argparse describes what the command accepts and prints help with: python -m auditor.main --help
    parser = argparse.ArgumentParser(description="Audit a web page for AI answer readiness.")
    parser.add_argument("url", help="the page to audit, e.g. example.com")
    parser.add_argument("--visibility", metavar="LOG.csv",
                        help="your AI visibility log (start from templates/visibility_log.csv)")
    args = parser.parse_args()

    # Check the log file exists BEFORE spending time downloading anything.
    visibility = Path(args.visibility) if args.visibility else None
    if visibility and not visibility.exists():
        print(f"Visibility log not found: {visibility}")
        sys.exit(1)

    outcome = run_audit(args.url, visibility)
    print_terminal(outcome.report)

    print("\nSaved:")
    print(f"  Report for people   : {outcome.html_path}")
    print(f"  Data for computers  : {outcome.json_path}")
    print(f'\nOpen the report with:  start "{outcome.html_path}"')


# This line means: only run main() when this file is run directly,
# not when another file imports it.
if __name__ == "__main__":
    main()
