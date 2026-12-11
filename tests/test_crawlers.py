"""
Tests for the three AI crawler checks, using fake robots.txt downloads.
"""

from pathlib import Path

from auditor.checks.crawlers import (
    check_ai_answer_crawlers, check_ai_training_crawlers, check_ai_user_fetchers, load_crawlers,
)
from auditor.fetcher import FetchResult, SiteFiles
from auditor.models import FAIL, INFO, PASS, WARN

FIXTURES = Path(__file__).parent / "fixtures"
PAGE = FetchResult(requested_url="https://example.com/blog/post", final_url="https://example.com/blog/post",
                   status_code=200, content_type="text/html")


def site_with_robots(text: str = "", status: int = 200, error: str = "") -> SiteFiles:
    """Build pretend site files whose robots.txt has the given text and status."""
    robots = FetchResult(requested_url="https://example.com/robots.txt",
                         final_url="https://example.com/robots.txt",
                         status_code=None if error else status, html=text, error=error)
    nothing = FetchResult(requested_url="", status_code=404)
    return SiteFiles(robots=robots, sitemap=nothing, sitemap_declared=False, llms=nothing)


# ---------- The data file ----------

def test_crawler_file_is_complete():
    crawlers = load_crawlers()
    assert len(crawlers) > 0
    for crawler in crawlers:
        assert crawler["group"] in ("answer", "user", "training"), crawler["token"]
        assert crawler["docs"].startswith("https://"), crawler["token"]
        assert crawler["token"] and crawler["company"] and crawler["purpose"]


# ---------- Blocking only a training crawler ----------

def test_blocking_only_gptbot_does_not_fail_answer_check():
    site = site_with_robots((FIXTURES / "robots_block_gptbot.txt").read_text(encoding="utf-8"))
    assert check_ai_answer_crawlers(PAGE, None, site).status == PASS
    assert check_ai_user_fetchers(PAGE, None, site).status == PASS


def test_blocking_gptbot_is_reported_but_only_as_info():
    site = site_with_robots((FIXTURES / "robots_block_gptbot.txt").read_text(encoding="utf-8"))
    result = check_ai_training_crawlers(PAGE, None, site)
    assert result.status == INFO
    assert "GPTBot (OpenAI): BLOCKED" in result.evidence


# ---------- Blocking answer crawlers ----------

def test_blocking_oai_searchbot_fails_and_names_the_line():
    site = site_with_robots("User-agent: OAI-SearchBot\nDisallow: /")
    result = check_ai_answer_crawlers(PAGE, None, site)
    assert result.status == FAIL
    assert "1 of" in result.evidence
    assert 'OAI-SearchBot (OpenAI): BLOCKED by line 2: "Disallow: /"' in result.evidence


def test_blocking_everyone_fails_answer_and_warns_user_fetchers():
    site = site_with_robots("User-agent: *\nDisallow: /")
    assert check_ai_answer_crawlers(PAGE, None, site).status == FAIL
    assert check_ai_user_fetchers(PAGE, None, site).status == WARN
    assert check_ai_training_crawlers(PAGE, None, site).status == INFO


def test_block_on_other_folder_does_not_affect_this_page():
    site = site_with_robots("User-agent: *\nDisallow: /private/")
    assert check_ai_answer_crawlers(PAGE, None, site).status == PASS


# ---------- What the robots.txt download itself means (RFC 9309) ----------

def test_missing_robots_txt_means_everything_allowed():
    site = site_with_robots(status=404)
    result = check_ai_answer_crawlers(PAGE, None, site)
    assert result.status == PASS
    assert "No robots.txt" in result.evidence


def test_server_error_on_robots_txt_is_a_warning():
    site = site_with_robots(status=503)
    result = check_ai_answer_crawlers(PAGE, None, site)
    assert result.status == WARN
    assert "assume the whole site is blocked" in result.evidence


def test_robots_txt_refused_with_rules_is_not_treated_as_missing():
    # Found on Stack Overflow in Milestone 8: status 418 ("I'm a teapot") together with
    # rules that block everything. The standard's "4xx means no robots.txt" would wrongly say "all allowed".
    site = site_with_robots("User-agent: *\nDisallow: /", status=418)
    result = check_ai_answer_crawlers(PAGE, None, site)
    assert result.status == WARN
    assert "refused our auditor (status 418)" in result.evidence
    answer_count = sum(1 for c in load_crawlers() if c["group"] == "answer")
    assert f"would block {answer_count} of {answer_count}" in result.evidence
    assert "may access everything" not in result.evidence
    assert check_ai_training_crawlers(PAGE, None, site).status == INFO


def test_robots_txt_403_without_rules_is_a_warning():
    site = site_with_robots("", status=403)
    result = check_ai_answer_crawlers(PAGE, None, site)
    assert result.status == WARN
    assert "could not be confirmed" in result.evidence


def test_unreachable_robots_txt_is_a_warning():
    site = site_with_robots(error="Timed out after 15 seconds.")
    assert check_ai_answer_crawlers(PAGE, None, site).status == WARN


def test_training_check_never_passes_or_fails():
    for site in (site_with_robots(status=404), site_with_robots(status=503), site_with_robots("")):
        assert check_ai_training_crawlers(PAGE, None, site).status == INFO


def test_not_checked_when_page_failed():
    failed = FetchResult(requested_url="https://example.com/", error="Could not connect.")
    assert check_ai_answer_crawlers(failed, None, None).status == INFO
