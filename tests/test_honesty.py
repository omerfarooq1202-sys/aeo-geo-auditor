"""
Tests that keep the tool honest as it grows.

1. Every check must be explained in docs/METHODOLOGY.md, with the SAME evidence level the code uses.
   If someone adds a check and forgets to document it, or changes its evidence level in only one place,
   these tests fail.
2. The same input must always give the same output (no randomness).
"""

import re
from pathlib import Path

from auditor.checks import run_all_checks
from auditor.fetcher import FetchResult
from auditor.parser import parse_html
from auditor.visibility import visibility_results

ROOT = Path(__file__).parents[1]
METHODOLOGY = (ROOT / "docs" / "METHODOLOGY.md").read_text(encoding="utf-8")
FIXTURES = ROOT / "tests" / "fixtures"
OK = FetchResult(requested_url="https://tea.example.com/guide", final_url="https://tea.example.com/guide",
                 status_code=200, content_type="text/html")


def all_results():
    html = (FIXTURES / "article_page.html").read_text(encoding="utf-8")
    page = parse_html(html, OK.final_url)
    return run_all_checks(OK, page, None) + visibility_results(FIXTURES / "visibility_sample.csv")


def documented_sections() -> dict[str, str]:
    """Split METHODOLOGY.md into {check_id: that check's section text}."""
    parts = re.split(r"^### `([a-z_]+)`", METHODOLOGY, flags=re.M)
    # re.split with a group returns: [before, id1, text1, id2, text2, ...]
    return {parts[i]: parts[i + 1] for i in range(1, len(parts), 2)}


def test_every_check_is_documented():
    sections = documented_sections()
    for result in all_results():
        assert result.check_id in sections, f"{result.check_id} is missing from docs/METHODOLOGY.md"


def test_no_documented_check_is_missing_from_the_code():
    produced = {r.check_id for r in all_results()}
    for check_id in documented_sections():
        assert check_id in produced, f"METHODOLOGY.md documents {check_id}, but no check produces it"


def test_documented_evidence_level_matches_the_code():
    sections = documented_sections()
    for result in all_results():
        if result.evidence_level == "measured outcome":
            continue        # category C states its level once for the whole section
        match = re.search(r"\*\*Evidence level:\*\* (documented|best practice|unconfirmed)",
                          sections[result.check_id])
        assert match, f"{result.check_id}: no 'Evidence level:' line in METHODOLOGY.md"
        assert match.group(1).strip() == result.evidence_level, (
            f"{result.check_id}: code says '{result.evidence_level}', docs say '{match.group(1).strip()}'")


def test_same_input_gives_same_output():
    first = all_results()
    second = all_results()
    assert first == second
