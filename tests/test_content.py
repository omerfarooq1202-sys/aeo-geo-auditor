"""
Tests for the Category B (content structure) checks.

The main sample is tests/fixtures/article_page.html. Its correct answers, worked out by hand:
  - Headings: H1, H2, H2, H2, H3, H2, H4  -> one skip (H2 "Why does my tea..." -> H4)
  - Question headings: 4. Two are answered by a paragraph; two are followed directly by a sub-heading.
  - Main content: 5 paragraphs, 1 list (the 3 steps), 1 table. The menu list is outside <main>.
  - Paragraph words: 28 + 29 + 15 + 17 + 15 = 104 (enough for a readability score)
  - Author "Sam Lee" (structured data); published 2026-03-01 (meta tag); updated 2026-06-15 (structured data)
  - Outbound links in main: example.org and journal.example.net (Twitter is in the menu, so it doesn't count)
"""

from pathlib import Path

from auditor.checks.content import (
    check_content_length, check_heading_structure, check_lists_and_tables, check_question_headings,
    check_readability, check_trust_signals, is_question,
)
from auditor.fetcher import FetchResult
from auditor.models import CONTENT, INFO, PASS, WARN, FAIL, Heading, PageData
from auditor.parser import parse_html

FIXTURES = Path(__file__).parent / "fixtures"
OK = FetchResult(requested_url="https://tea.example.com/guide", final_url="https://tea.example.com/guide",
                 status_code=200, content_type="text/html")


def article() -> PageData:
    html = (FIXTURES / "article_page.html").read_text(encoding="utf-8")
    return parse_html(html, "https://tea.example.com/guide")


# ---------- What the parser found on the article ----------

def test_article_main_content_facts():
    page = article()
    assert len(page.paragraphs) == 5            # the footer paragraph is excluded
    assert page.list_count == 1                 # the nav menu list is excluded
    assert page.table_count == 1
    assert sum(len(p.split()) for p in page.paragraphs) == 104


def test_article_trust_facts():
    page = article()
    assert page.author == 'structured data author: "Sam Lee"'
    assert page.date_published == "2026-03-01"
    assert page.date_modified == "2026-06-15"
    assert page.outbound_hosts == ["example.org", "journal.example.net"]


# ---------- check_heading_structure ----------

def test_article_heading_skip_is_found():
    result = check_heading_structure(OK, article())
    assert result.status == WARN
    assert "1 skipped level" in result.evidence
    assert "H2 \"Why does my tea taste bitter?\" -> H4" in result.evidence


def test_clean_outline_passes():
    page = PageData(url="x", headings=[Heading(1, "A"), Heading(2, "B"), Heading(3, "C"), Heading(2, "D")])
    assert check_heading_structure(OK, page).status == PASS


def test_going_back_up_levels_is_not_a_skip():
    page = PageData(url="x", headings=[Heading(1, "A"), Heading(2, "B"), Heading(3, "C"), Heading(4, "D"),
                                       Heading(2, "E")])
    assert check_heading_structure(OK, page).status == PASS


def test_missing_h1_warns():
    page = PageData(url="x", headings=[Heading(2, "A"), Heading(3, "B")])
    result = check_heading_structure(OK, page)
    assert result.status == WARN
    assert "no H1" in result.evidence


def test_two_h1s_are_noted_but_not_warned():
    page = PageData(url="x", headings=[Heading(1, "A"), Heading(1, "B")])
    result = check_heading_structure(OK, page)
    assert result.status == PASS
    assert "2 H1s" in result.evidence


# ---------- check_question_headings ----------

def test_article_question_headings():
    result = check_question_headings(OK, article())
    assert result.status == WARN
    assert "4 question heading(s), 2 without a direct answer" in result.evidence


def test_no_question_headings_is_info():
    page = PageData(url="x", headings=[Heading(1, "Our services")])
    assert check_question_headings(OK, page).status == INFO


def test_is_question():
    assert is_question("How to brew green tea")
    assert is_question("Is green tea healthy?")
    assert is_question("  what is AEO  ")
    assert not is_question("Do more with less")        # starts with "do" but isn't a question
    assert not is_question("Will Smith's best films")
    assert not is_question("Somewhat interesting")     # "what" inside a word doesn't count
    assert not is_question("")


# ---------- check_readability ----------

def test_article_readability_is_scored():
    result = check_readability(OK, article())
    assert result.status == PASS
    assert "Flesch Reading Ease" in result.evidence


def test_short_text_is_not_scored():
    page = PageData(url="x", lang="en", paragraphs=["Just a few words here."])
    result = check_readability(OK, page)
    assert result.status == INFO
    assert "Not scored" in result.evidence


def test_non_english_is_not_scored():
    page = PageData(url="x", lang="fr", paragraphs=["mot " * 200])
    result = check_readability(OK, page)
    assert result.status == INFO
    assert "fr" in result.evidence


def test_very_difficult_text_warns():
    # One enormous sentence full of long words: Flesch scores this "very difficult".
    # 10 words x 12 = 120 words, above the 100-word minimum for scoring.
    sentence = ("Comprehensive institutional interdisciplinary considerations notwithstanding, "
                "organizational implementation necessitates extraordinarily sophisticated "
                "methodological infrastructure, ") * 12
    page = PageData(url="x", lang="en", paragraphs=[sentence + "."])
    assert check_readability(OK, page).status == WARN


# ---------- check_lists_and_tables / check_content_length / check_trust_signals ----------

def test_article_lists_and_tables_pass():
    assert check_lists_and_tables(OK, article()).status == PASS


def test_no_lists_is_info_not_warning():
    assert check_lists_and_tables(OK, PageData(url="x")).status == INFO


def test_content_length_is_always_info():
    assert check_content_length(OK, article()).status == INFO


def test_article_trust_signals_pass():
    result = check_trust_signals(OK, article())
    assert result.status == PASS
    assert "Sam Lee" in result.evidence
    assert "example.org" in result.evidence


def test_missing_author_is_info():
    assert check_trust_signals(OK, PageData(url="x")).status == INFO


# ---------- Rules for every content check ----------

def test_content_checks_never_fail_and_are_labeled_heuristic():
    from auditor.checks import ALL_CHECKS
    page = article()
    for check in ALL_CHECKS:
        result = check(OK, page, None)
        if result.category == CONTENT:
            assert result.status != FAIL, f"{check.__name__} must not FAIL: it's a heuristic"
            assert result.evidence_level in ("best practice", "unconfirmed"), check.__name__


def test_content_checks_skip_bot_check_pages():
    html = (FIXTURES / "bot_check_page.html").read_text(encoding="utf-8")
    page = parse_html(html, "https://www.reddit.com/")
    for check in (check_heading_structure, check_question_headings, check_readability, check_trust_signals):
        result = check(OK, page)
        assert result.status == INFO
        assert "bot-check" in result.evidence
