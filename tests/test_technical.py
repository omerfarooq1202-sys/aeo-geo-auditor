"""
Tests for the Category A (technical) checks.

We never use the internet here. Instead we build fake FetchResults by hand,
so we know exactly what the right verdict should be.
"""

from pathlib import Path

from auditor.checks.technical import (
    check_canonical, check_http_status, check_https, check_indexing_directives, check_language,
    check_llms_txt, check_meta_description, check_sitemap, check_structured_data,
    check_text_without_javascript, check_title,
)
from auditor.fetcher import FetchResult, SiteFiles
from auditor.models import FAIL, INFO, PASS, WARN, PageData
from auditor.parser import parse_html

FIXTURES = Path(__file__).parent / "fixtures"


def fake_fetch(status=200, final_url="https://example.com/", requested_url=None,
               redirects=None, error="", headers=None, content_type="text/html", html=""):
    """Build a pretend download result. Values not given use sensible defaults."""
    return FetchResult(
        requested_url=requested_url or final_url,
        final_url=final_url if not error else "",
        status_code=status if not error else None,
        content_type=content_type,
        redirects=redirects or [],
        headers=headers or {},
        html=html,
        error=error,
    )


def fake_site(sitemap=None, declared=True, llms=None):
    """Build pretend site files. Anything not given is a 404."""
    missing = fake_fetch(status=404, final_url="https://example.com/missing")
    return SiteFiles(robots=missing, sitemap=sitemap or missing, sitemap_declared=declared,
                     llms=llms or missing)


# ---------- check_http_status ----------

def test_status_200_passes():
    assert check_http_status(fake_fetch(status=200), None).status == PASS


def test_status_404_fails():
    result = check_http_status(fake_fetch(status=404), None)
    assert result.status == FAIL
    assert "404" in result.evidence     # the evidence must show the real number


def test_status_500_fails():
    assert check_http_status(fake_fetch(status=500), None).status == FAIL


def test_status_200_bot_check_page_warns():
    # Found on Reddit: "200 OK" but the content was a "prove you're a browser" page.
    html = (FIXTURES / "bot_check_page.html").read_text(encoding="utf-8")
    page = parse_html(html, "https://www.reddit.com/")
    result = check_http_status(fake_fetch(), page)
    assert result.status == WARN
    assert "bot-check page" in result.evidence
    assert check_title(fake_fetch(), page).status == INFO     # title "Reddit" is not judged


def test_sitemap_answered_with_bot_check_is_info():
    html = (FIXTURES / "bot_check_page.html").read_text(encoding="utf-8")
    sitemap = fake_fetch(final_url="https://www.reddit.com/sitemap.xml", html=html)
    result = check_sitemap(fake_fetch(), None, fake_site(sitemap=sitemap, declared=False))
    assert result.status == INFO
    assert "bot-check" in result.evidence


def test_status_403_warns_because_only_our_tool_was_refused():
    # Found on a real site: the server blocked our auditor, which doesn't prove real crawlers are blocked.
    result = check_http_status(fake_fetch(status=403), None)
    assert result.status == WARN
    assert "refused our auditor" in result.evidence


def test_no_response_fails_with_reason():
    result = check_http_status(fake_fetch(error="Timed out after 15 seconds."), None)
    assert result.status == FAIL
    assert "Timed out" in result.evidence


def test_redirect_is_mentioned_in_evidence():
    result = check_http_status(fake_fetch(redirects=["http://example.com/"]), None)
    assert result.status == PASS
    assert "1 redirect" in result.evidence


# ---------- check_https ----------

def test_https_passes():
    assert check_https(fake_fetch(final_url="https://example.com/"), None).status == PASS


def test_plain_http_fails():
    assert check_https(fake_fetch(final_url="http://example.com/"), None).status == FAIL


def test_http_redirected_to_https_passes_and_says_so():
    fetch = fake_fetch(requested_url="http://example.com/", final_url="https://example.com/",
                       redirects=["http://example.com/"])
    result = check_https(fetch, None)
    assert result.status == PASS
    assert "redirects to https" in result.evidence


def test_https_not_checked_when_download_failed():
    assert check_https(fake_fetch(error="Could not connect."), None).status == INFO


# ---------- check_title ----------

def test_title_present_passes_and_reports_length():
    page = PageData(url="https://example.com/", title="How to Brew Green Tea")
    result = check_title(fake_fetch(), page)
    assert result.status == PASS
    assert "21 characters" in result.evidence


def test_missing_title_fails():
    page = PageData(url="https://example.com/", title="")
    assert check_title(fake_fetch(), page).status == FAIL


def test_title_not_checked_without_a_page():
    assert check_title(fake_fetch(), None).status == INFO


def test_title_not_checked_on_a_404_error_page():
    # The Milestone 3 problem: a 404 page's own title used to be "passed".
    page = PageData(url="https://example.com/missing", title="Example Domain")
    result = check_title(fake_fetch(status=404), page)
    assert result.status == INFO
    assert "404" in result.evidence


# ---------- check_indexing_directives ----------

def test_no_directives_passes():
    page = PageData(url="https://example.com/")
    assert check_indexing_directives(fake_fetch(), page).status == PASS


def test_meta_noindex_fails():
    page = PageData(url="https://example.com/", meta_robots="noindex, follow")
    assert check_indexing_directives(fake_fetch(), page).status == FAIL


def test_meta_none_fails():
    page = PageData(url="https://example.com/", meta_robots="none")
    assert check_indexing_directives(fake_fetch(), page).status == FAIL


def test_noindex_in_server_header_fails():
    page = PageData(url="https://example.com/")
    fetch = fake_fetch(headers={"x-robots-tag": "noindex"})
    result = check_indexing_directives(fetch, page)
    assert result.status == FAIL
    assert "X-Robots-Tag" in result.evidence


def test_nosnippet_warns():
    page = PageData(url="https://example.com/", meta_robots="nosnippet")
    assert check_indexing_directives(fake_fetch(), page).status == WARN


def test_max_snippet_zero_warns_but_other_values_pass():
    page = PageData(url="https://example.com/", meta_robots="max-snippet:0")
    assert check_indexing_directives(fake_fetch(), page).status == WARN
    page = PageData(url="https://example.com/", meta_robots="max-snippet:50")
    assert check_indexing_directives(fake_fetch(), page).status == PASS


def test_word_containing_noindex_is_not_mistaken_for_it():
    page = PageData(url="https://example.com/", meta_robots="index, follow, max-image-preview:large")
    assert check_indexing_directives(fake_fetch(), page).status == PASS


# ---------- check_canonical ----------

def canonical_page(href, count=1, hrefs=None):
    hrefs = hrefs if hrefs is not None else ([href] * count if href else [])
    return PageData(url="https://example.com/tea", canonical=href, canonical_count=count, canonical_hrefs=hrefs)


def test_canonical_to_self_passes():
    fetch = fake_fetch(final_url="https://example.com/tea")
    assert check_canonical(fetch, canonical_page("https://example.com/tea")).status == PASS


def test_relative_canonical_and_trailing_slash_still_match():
    fetch = fake_fetch(final_url="https://example.com/tea")
    assert check_canonical(fetch, canonical_page("/tea/")).status == PASS


def test_canonical_to_other_page_warns():
    fetch = fake_fetch(final_url="https://example.com/tea")
    result = check_canonical(fetch, canonical_page("https://example.com/coffee"))
    assert result.status == WARN
    assert "DIFFERENT" in result.evidence


def test_missing_canonical_is_info_not_failure():
    fetch = fake_fetch(final_url="https://example.com/tea")
    assert check_canonical(fetch, canonical_page("", count=0)).status == INFO


def test_two_identical_canonicals_pass_with_a_note():
    # Found on BBC News in Milestone 8: the same canonical tag written twice. Not a conflict.
    fetch = fake_fetch(final_url="https://example.com/tea")
    result = check_canonical(fetch, canonical_page("https://example.com/tea", count=2))
    assert result.status == PASS
    assert "2 identical tags" in result.evidence


def test_two_different_canonicals_warn():
    fetch = fake_fetch(final_url="https://example.com/tea")
    page = canonical_page("https://example.com/tea", count=2,
                          hrefs=["https://example.com/tea", "https://example.com/coffee"])
    result = check_canonical(fetch, page)
    assert result.status == WARN
    assert "DIFFERENT addresses" in result.evidence


# ---------- check_text_without_javascript ----------

def test_javascript_only_page_warns():
    html = (FIXTURES / "js_only_page.html").read_text(encoding="utf-8")
    page = parse_html(html, "https://example.com/")
    result = check_text_without_javascript(fake_fetch(), page)
    assert result.status == WARN
    assert page.script_count == 2


def test_normal_page_passes():
    html = (FIXTURES / "good_page.html").read_text(encoding="utf-8")
    page = parse_html(html, "https://example.com/green-tea")
    assert page.script_count == 0          # its only script is JSON-LD data, which doesn't count
    # The good page has 39 words: under 50, but with no scripts it's simply a short page, not a JS page.
    assert check_text_without_javascript(fake_fetch(), page).status == PASS


# ---------- check_sitemap ----------

SITEMAP_XML = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://example.com/</loc></url>
  <url><loc>https://example.com/tea</loc></url>
</urlset>"""


def test_valid_sitemap_passes_and_counts_entries():
    sitemap = fake_fetch(final_url="https://example.com/sitemap.xml", content_type="application/xml",
                         html=SITEMAP_XML)
    result = check_sitemap(fake_fetch(), None, fake_site(sitemap=sitemap))
    assert result.status == PASS
    assert "2 entries" in result.evidence
    assert "listed in robots.txt" in result.evidence


def test_sitemap_index_passes():
    xml = ('<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
           '<sitemap><loc>https://example.com/a.xml</loc></sitemap></sitemapindex>')
    sitemap = fake_fetch(final_url="https://example.com/sitemap.xml", html=xml)
    result = check_sitemap(fake_fetch(), None, fake_site(sitemap=sitemap))
    assert result.status == PASS
    assert "index" in result.evidence


def test_missing_sitemap_warns():
    result = check_sitemap(fake_fetch(), None, fake_site(declared=False))
    assert result.status == WARN
    assert "robots.txt lists none" in result.evidence


def test_sitemap_refused_is_not_reported_as_missing():
    # Found on a real site: a 403 does NOT mean the sitemap doesn't exist.
    sitemap = fake_fetch(status=403, final_url="https://example.com/sitemap.xml")
    result = check_sitemap(fake_fetch(), None, fake_site(sitemap=sitemap))
    assert result.status == INFO
    assert "No sitemap" not in result.evidence


def test_html_page_pretending_to_be_sitemap_warns():
    sitemap = fake_fetch(final_url="https://example.com/sitemap.xml",
                         html="<html><body>Page not found & stuff</body></html>")
    assert check_sitemap(fake_fetch(), None, fake_site(sitemap=sitemap)).status == WARN


# ---------- check_meta_description / check_language / check_structured_data ----------

def test_meta_description_present_passes_missing_is_info():
    assert check_meta_description(fake_fetch(), PageData(url="x", meta_description="Hi")).status == PASS
    assert check_meta_description(fake_fetch(), PageData(url="x")).status == INFO


def test_language_present_passes_missing_warns():
    assert check_language(fake_fetch(), PageData(url="x", lang="en")).status == PASS
    assert check_language(fake_fetch(), PageData(url="x")).status == WARN


def test_valid_structured_data_passes_and_lists_types():
    html = (FIXTURES / "good_page.html").read_text(encoding="utf-8")
    result = check_structured_data(fake_fetch(), parse_html(html, "https://example.com/"))
    assert result.status == PASS
    assert "Article, Person" in result.evidence


def test_broken_structured_data_fails():
    html = (FIXTURES / "bad_page.html").read_text(encoding="utf-8")
    page = parse_html(html, "https://example.com/")
    result = check_structured_data(fake_fetch(), page)
    assert result.status == FAIL
    assert "broken JSON" in result.evidence


def test_no_structured_data_is_info():
    assert check_structured_data(fake_fetch(), PageData(url="x")).status == INFO


# ---------- check_llms_txt ----------

def test_llms_txt_found_is_info():
    llms = fake_fetch(final_url="https://example.com/llms.txt", content_type="text/plain",
                      html="# Example\n> A site about tea.\n")
    result = check_llms_txt(fake_fetch(), None, fake_site(llms=llms))
    assert result.status == INFO
    assert "Found" in result.evidence


def test_llms_txt_soft_404_html_is_not_counted():
    llms = fake_fetch(final_url="https://example.com/llms.txt", content_type="text/html",
                      html="<html>Welcome to our homepage</html>")
    result = check_llms_txt(fake_fetch(), None, fake_site(llms=llms))
    assert "No llms.txt" in result.evidence


# ---------- Rules every check must follow ----------

def test_every_check_declares_category_and_evidence_level():
    from auditor.checks import ALL_CHECKS
    page = PageData(url="https://example.com/", title="Hi")
    for check in ALL_CHECKS:
        result = check(fake_fetch(), page, fake_site())
        assert result.check_id, f"{check.__name__} has no check_id"
        assert result.category, f"{check.__name__} has no category"
        assert result.evidence_level in ("documented", "best practice", "unconfirmed")
        assert result.evidence, f"{check.__name__} gave no evidence"
