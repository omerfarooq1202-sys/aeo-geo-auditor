"""
cross_check.py: measures every important fact a SECOND way and compares it with the auditor.

The idea: if two independent methods agree, we can trust the result much more.
If they disagree, one of them is wrong, and we investigate which.

  Fact                 Auditor's method                   Independent reference
  -------------------  ---------------------------------  ----------------------------------------
  HTTP status          requests library                   urllib.request (Python's built-in downloader)
  Title                BeautifulSoup                      a simple text pattern (regex)
  JSON-LD blocks       BeautifulSoup + json               a text pattern + json
  Canonical tags       BeautifulSoup                      a text pattern
  noindex              BeautifulSoup + our rules          a text pattern
  robots.txt answers   our RFC 9309 reader (robots.py)    Protego (Scrapy's reader, follows Google's rules)
                                                          + Python's built-in reader (known to differ)

Run:  python validation/cross_check.py
It writes the results to docs/validation_results.md.
"""

import html as html_lib
import json
import re
import sys
import urllib.error
import urllib.request
import urllib.robotparser
from datetime import date
from pathlib import Path

# Let this script import the auditor package from the project folder.
PROJECT = Path(__file__).parents[1]
sys.path.insert(0, str(PROJECT))

from protego import Protego     # noqa: E402  (imported after the path is set up)

from auditor.checks.crawlers import load_crawlers                  # noqa: E402
from auditor.fetcher import USER_AGENT, fetch_page, fetch_site_files  # noqa: E402
from auditor.parser import parse_html                                # noqa: E402
from auditor.robots import is_allowed, parse_robots                  # noqa: E402

SITES = [
    "https://en.wikipedia.org/wiki/Search_engine_optimization",
    "https://www.python.org/",
    "https://github.com/",
    "https://www.nytimes.com/",
    "https://www.reddit.com/",
    "https://www.bbc.com/news",
    "https://developers.google.com/search/docs/fundamentals/seo-starter-guide",
    "https://www.cloudflare.com/",
    "https://stackoverflow.com/questions",
    "https://www.theguardian.com/international",
]


def reference_status(url: str) -> int | str:
    """Download with Python's built-in urllib instead of requests."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status
    except urllib.error.HTTPError as error:       # urllib treats 4xx/5xx as errors
        return error.code
    except Exception as error:                   # noqa: BLE001
        return f"error: {type(error).__name__}"


def squash(text: str) -> str:
    """Collapse runs of spaces/newlines, so formatting differences don't count as disagreements."""
    return " ".join(text.split())


def reference_title(raw: str) -> str:
    match = re.search(r"<title[^>]*>(.*?)</title>", raw, re.S | re.I)
    return squash(html_lib.unescape(match.group(1))) if match else ""


def reference_json_ld(raw: str) -> tuple[int, int]:
    """(number of blocks, number that parse as JSON)."""
    blocks = re.findall(r"<script[^>]*type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>", raw, re.S | re.I)
    valid = 0
    for block in blocks:
        try:
            json.loads(block)
            valid += 1
        except json.JSONDecodeError:
            pass
    return len(blocks), valid


def reference_canonical_count(raw: str) -> int:
    return len(re.findall(r"<link[^>]*rel=[\"']?canonical[\"']?[^>]*>", raw, re.I))


def reference_noindex(raw: str, header: str) -> bool:
    metas = re.findall(r"<meta[^>]*name=[\"']?robots[\"']?[^>]*>", raw, re.I)
    text = " ".join(metas).lower() + " " + header.lower()
    return bool(re.search(r"\b(noindex|none)\b", text))


def check_site(url: str) -> tuple[list[tuple], list[str]]:
    """Returns (rows for the table, notes about robots.txt disagreements)."""
    rows, notes = [], []
    fetch = fetch_page(url)
    if fetch.error:
        return [(url, "download", fetch.error, "-", "n/a")], notes

    page = parse_html(fetch.html, fetch.final_url) if "html" in fetch.content_type.lower() else None
    raw = fetch.html

    def add(item, ours, reference):
        rows.append((url, item, ours, reference, "yes" if ours == reference else "NO"))

    add("HTTP status", fetch.status_code, reference_status(url))
    if page and not page.bot_check:
        add("Title", squash(page.title), reference_title(raw))
        add("JSON-LD blocks (total, valid)",
            (len(page.json_ld), sum(b.valid for b in page.json_ld)), reference_json_ld(raw))
        add("Canonical tag count", page.canonical_count, reference_canonical_count(raw))
        ours_noindex = bool(re.search(r"\b(noindex|none)\b",
                                      f"{page.meta_robots} {fetch.headers.get('x-robots-tag', '')}".lower()))
        add("noindex", ours_noindex, reference_noindex(raw, fetch.headers.get("x-robots-tag", "")))
    elif page and page.bot_check:
        rows.append((url, "page content", "bot-check page detected", "-", "skipped"))

    # robots.txt: run all three readers on the SAME downloaded text, for every known crawler.
    site = fetch_site_files(fetch.final_url)
    if site.robots.ok:
        text = site.robots.html
        ours_groups = parse_robots(text)
        protego = Protego.parse(text)
        stdlib = urllib.robotparser.RobotFileParser()
        stdlib.parse(text.splitlines())

        crawlers = load_crawlers()
        agree_protego = agree_stdlib = 0
        for crawler in crawlers:
            token = crawler["token"]
            ours = is_allowed(ours_groups, token, fetch.final_url).allowed
            theirs = protego.can_fetch(fetch.final_url, token)
            builtin = stdlib.can_fetch(token, fetch.final_url)
            agree_protego += ours == theirs
            agree_stdlib += ours == builtin
            if ours != theirs:
                notes.append(f"{url} | {token}: ours={ours}, Protego={theirs}")
            if ours != builtin:
                notes.append(f"{url} | {token}: ours={ours}, Python built-in={builtin}")
        n = len(crawlers)
        rows.append((url, "robots.txt vs Protego", f"{agree_protego}/{n} agree", "", "yes" if agree_protego == n else "NO"))
        rows.append((url, "robots.txt vs Python built-in", f"{agree_stdlib}/{n} agree", "",
                     "yes" if agree_stdlib == n else "differs"))
    else:
        rows.append((url, "robots.txt", f"status {site.robots.status_code or site.robots.error}", "-", "n/a"))

    return rows, notes


def main() -> None:
    all_rows, all_notes = [], []
    for url in SITES:
        print(f"Checking {url} ...")
        rows, notes = check_site(url)
        all_rows += rows
        all_notes += notes

    lines = [
        "# Validation results (generated)",
        "",
        f"Generated {date.today().isoformat()} by `validation/cross_check.py`. "
        "Each fact was measured by the auditor and by an independent method.",
        "",
        "| Site | Fact | Auditor | Reference | Agree? |",
        "|---|---|---|---|---|",
    ]
    for url, item, ours, reference, agree in all_rows:
        lines.append(f"| {url} | {item} | {str(ours).replace('|', '/')} | {str(reference).replace('|', '/')} | {agree} |")
    lines += ["", "## robots.txt disagreements, crawler by crawler", ""]
    lines += [f"- {note}" for note in all_notes] or ["- None."]

    out = PROJECT / "docs" / "validation_results.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")

    total = sum(1 for r in all_rows if r[4] in ("yes", "NO"))
    agreed = sum(1 for r in all_rows if r[4] == "yes")
    print(f"\n{agreed} of {total} comparisons agree. Details: {out}")
    for r in all_rows:
        if r[4] in ("NO", "differs"):
            print(f"  {r[4]:8} {r[0]} | {r[1]} | auditor={r[2]} | reference={r[3]}")
    if all_notes:
        print("\nrobots.txt disagreements:")
        for note in all_notes:
            print("  " + note)


if __name__ == "__main__":
    main()
