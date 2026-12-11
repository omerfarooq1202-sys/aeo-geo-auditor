"""
Tests for parser.py.

How pytest works: it finds every function whose name starts with "test_" and runs it.
Inside, "assert" means "this must be true". If any assert is false, the test fails
and pytest shows you exactly which one.
"""

from pathlib import Path    # built in: a convenient way to build file paths

from auditor.parser import parse_html

# The folder holding our sample pages, worked out relative to this test file.
FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> str:
    """Read a sample page from the fixtures folder."""
    return (FIXTURES / name).read_text(encoding="utf-8")


# ---------- The good page ----------

def test_good_page_basic_metadata():
    page = parse_html(load("good_page.html"), "https://example.com/green-tea")
    assert page.title == "How to Brew Green Tea"
    assert page.meta_description == "A simple guide to brewing green tea at the right temperature."
    assert page.canonical == "https://example.com/green-tea"
    assert page.lang == "en"
    assert page.meta_robots == ""


def test_good_page_headings_in_order():
    page = parse_html(load("good_page.html"), "https://example.com/green-tea")
    levels = [h.level for h in page.headings]
    assert levels == [1, 2, 2]
    assert page.headings[1].text == "What temperature should the water be?"


def test_good_page_json_ld_types():
    page = parse_html(load("good_page.html"), "https://example.com/green-tea")
    assert len(page.json_ld) == 1
    assert page.json_ld[0].valid is True
    assert page.json_ld[0].types == ["Article", "Person"]   # Person is nested inside "author"


def test_good_page_word_count():
    page = parse_html(load("good_page.html"), "https://example.com/green-tea")
    # Counted by hand: the h1 (5) + 3 paragraphs (10 + 7 + 6) + two h2s (6 + 5) = 39 words.
    # The <title> is inside <head>, which readers don't see as body text, so it isn't counted.
    assert page.word_count == 39


# ---------- The bad page ----------

def test_bad_page_empty_title_is_treated_as_missing():
    page = parse_html(load("bad_page.html"), "https://example.com/bad")
    assert page.title == ""


def test_bad_page_noindex_and_missing_lang():
    page = parse_html(load("bad_page.html"), "https://example.com/bad")
    assert page.meta_robots == "noindex"
    assert page.lang == ""


def test_bad_page_broken_json_ld_is_flagged_not_crashed():
    page = parse_html(load("bad_page.html"), "https://example.com/bad")
    assert len(page.json_ld) == 1
    assert page.json_ld[0].valid is False
    assert page.json_ld[0].error != ""


def test_script_text_is_not_counted_as_words():
    page = parse_html(load("bad_page.html"), "https://example.com/bad")
    assert "secret" not in page.visible_text
    assert "these words are code" not in page.visible_text


# ---------- Small edge cases ----------

def test_json_ld_graph_and_type_lists():
    html = """<script type="application/ld+json">
    {"@graph": [{"@type": "Article"}, {"@type": ["Organization", "LocalBusiness"]}]}
    </script>"""
    page = parse_html(html, "https://example.com")
    assert page.json_ld[0].types == ["Article", "Organization", "LocalBusiness"]


def test_meta_description_name_is_case_insensitive():
    html = '<meta name="Description" content="Hello">'
    page = parse_html(html, "https://example.com")
    assert page.meta_description == "Hello"


def test_bot_check_page_is_detected():
    page = parse_html(load("bot_check_page.html"), "https://www.reddit.com/")
    assert page.bot_check == "requestsubmit"


def test_normal_pages_are_not_bot_checks():
    assert parse_html(load("good_page.html"), "https://example.com/").bot_check == ""
    assert parse_html(load("bad_page.html"), "https://example.com/").bot_check == ""


def test_long_article_mentioning_captcha_is_not_a_bot_check():
    html = "<p>" + "This article explains how a captcha works. " * 20 + "</p>"
    assert parse_html(html, "https://example.com/").bot_check == ""


def test_heading_following_text():
    page = parse_html(load("good_page.html"), "https://example.com/green-tea")
    assert page.headings[1].following_text == "Use water at about 80 degrees Celsius."


def test_heading_followed_by_heading_has_no_following_text():
    page = parse_html("<h2>Question?</h2><h3>Sub</h3><p>Text</p>", "https://example.com/")
    assert page.headings[0].following_text == ""
    assert page.headings[1].following_text == "Text"


def test_page_wrapped_in_a_form_keeps_its_content():
    # Some sites (e.g. older ASP.NET) put the whole page inside <form>.
    page = parse_html("<body><form><p>Real content here.</p></form></body>", "https://example.com/")
    assert page.paragraphs == ["Real content here."]


def test_punctuation_after_a_link_is_not_a_word():
    # Found while testing: "<a>review</a>." was read as "review ." and the "." counted as a word.
    page = parse_html('<p>Read <a href="/x">the review</a>.</p>', "https://example.com/")
    assert page.paragraphs == ["Read the review."]
    assert page.word_count == 3


def test_empty_html_does_not_crash():
    page = parse_html("", "https://example.com")
    assert page.title == ""
    assert page.word_count == 0
