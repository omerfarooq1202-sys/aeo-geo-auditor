"""
Tests for report.py.

pytest gives a test a temporary folder if the test asks for "tmp_path".
We save reports there, so tests never clutter the real reports/ folder.
"""

import json

from auditor.checks import run_all_checks
from auditor.fetcher import FetchResult
from auditor.models import CONTENT, TECHNICAL, VISIBILITY
from auditor.parser import parse_html
from auditor.report import build_report, render_html, report_basename, save_html, save_json


def make_report(description="A tea guide.", url="https://tea.example.com/guide"):
    html = (f"<html lang='en'><head><title>Green Tea Guide</title>"
            f"<meta name='description' content=\"{description}\"></head>"
            f"<body><h1>Hi</h1><p>Hello there.</p></body></html>")
    fetch = FetchResult(requested_url=url, final_url=url, status_code=200, content_type="text/html", html=html)
    page = parse_html(html, url)
    return build_report(fetch, page, None, run_all_checks(fetch, page, None))


# ---------- The report data ----------

def test_report_has_every_check_and_no_score():
    report = make_report()
    from auditor.checks import ALL_CHECKS
    assert len(report["checks"]) == len(ALL_CHECKS)
    text = json.dumps(report).lower()
    assert '"score"' not in text           # our rule: no invented overall score


def test_summary_counts_each_category_separately():
    report = make_report()
    summary = report["summary"]
    assert set(summary) == {TECHNICAL, CONTENT, VISIBILITY}
    for category, counts in summary.items():
        in_category = [c for c in report["checks"] if c["category"] == category]
        assert counts["total"] == len(in_category)
        assert counts["pass"] + counts["warn"] + counts["fail"] + counts["info"] == counts["total"]
    assert summary[VISIBILITY]["total"] == 0          # not measured until Milestone 7


def test_report_records_tool_version_and_time():
    report = make_report()
    assert report["tool_version"]
    assert "T" in report["audited_at"]                 # ISO format: 2026-12-11T14:30:05+00:00


# ---------- Saving files ----------

def test_json_file_can_be_read_back_identically(tmp_path):
    report = make_report()
    path = save_json(report, tmp_path)
    assert path.suffix == ".json"
    assert json.loads(path.read_text(encoding="utf-8")) == report


def test_html_file_is_saved(tmp_path):
    path = save_html(make_report(), tmp_path)
    text = path.read_text(encoding="utf-8")
    assert text.startswith("<!DOCTYPE html>")
    assert "Needs attention" in text
    assert "$" not in text.split("<style>")[0]        # every placeholder before the CSS was filled


def test_file_name_is_safe_and_names_the_site():
    name = report_basename(make_report(url="https://www.tea.example.com:8080/guide"))
    assert name.startswith("www.tea.example.com_8080_")
    assert not any(ch in name for ch in '<>:"/\\|?*')   # characters Windows forbids in file names


# ---------- Security ----------

def test_html_from_the_audited_site_is_escaped_not_executed():
    # A hostile site could put code in its meta description. It must appear as harmless text in our report.
    # (We first tried the <title>, but the parser reads <script> there as a tag, so the code never
    #  reached the report and the test proved nothing. The second assert below caught that.)
    report = make_report(description="<script>alert('hacked')</script>")
    assert "<script>alert('hacked')</script>" in json.dumps(report)   # the hostile text really is in the data
    page = render_html(report)
    assert "<script>alert" not in page
    assert "&lt;script&gt;alert" in page
