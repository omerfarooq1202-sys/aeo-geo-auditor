"""
content.py: Category B checks. Is the content organized so it's easy to quote?

IMPORTANT: every check in this file is a HEURISTIC (a rule of thumb).
They follow widely recommended writing and accessibility practices, but no AI company
has confirmed any of them as a factor in choosing sources. The report says so.

Because of that, these checks are gentle: they PASS, WARN or report INFO. They never FAIL.
"""

import re

import textstat     # the library we installed for readability formulas

from auditor.checks.technical import page_not_checkable
from auditor.fetcher import FetchResult, SiteFiles
from auditor.models import (
    BEST_PRACTICE, CONTENT, INFO, PASS, UNCONFIRMED, WARN,
    CheckResult, PageData,
)

# Words that start a question even without a "?" (e.g. "How to brew green tea").
# Words like "do", "can" or "will" are left out on purpose: "Do more with less" and
# "Will Smith's films" aren't questions. Headings ending in "?" always count.
QUESTION_WORDS = ("how", "what", "why", "when", "where", "who", "which")

# Readability formulas give unreliable numbers on very short texts.
# 100 words (a few paragraphs) is our own cutoff, chosen to avoid scoring scraps of text.
MIN_WORDS_FOR_READABILITY = 100

# Flesch Reading Ease bands from Rudolf Flesch's published scale (1948):
# 0-30 = "very difficult" (university graduate level). We warn only in that band.
FLESCH_VERY_DIFFICULT = 30


def check_heading_structure(fetch: FetchResult, page: PageData | None, site: SiteFiles | None = None) -> CheckResult:
    """Is there a main heading (H1), and do heading levels go down one step at a time?"""

    common = dict(
        check_id="heading_structure",
        name="Headings form a clear outline",
        category=CONTENT,
        why_it_matters="Headings are the page's outline. The W3C accessibility guidelines recommend not skipping "
                       "levels; a clear outline also makes sections easier for machines to separate.",
        evidence_level=BEST_PRACTICE,
    )

    reason = page_not_checkable(fetch, page)
    if reason:
        return CheckResult(**common, status=INFO, evidence=reason)

    if not page.headings:
        return CheckResult(**common, status=WARN, evidence="The page has no headings at all.")

    h1_count = sum(1 for h in page.headings if h.level == 1)

    # A "skip" is a jump DOWN by more than one level, e.g. H2 followed directly by H4.
    # Jumping back UP (H4 then H2) is normal: it starts a new section.
    skips = []
    for before, after in zip(page.headings, page.headings[1:]):   # zip pairs each heading with the next
        if after.level > before.level + 1:
            skips.append(f'H{before.level} "{before.text[:40]}" -> H{after.level} "{after.text[:40]}"')

    outline = " ".join(f"H{h.level}" for h in page.headings[:20])
    evidence = f"{len(page.headings)} headings, {h1_count} H1. Order: {outline}" + (" ..." if len(page.headings) > 20 else "")

    problems = []
    if h1_count == 0:
        problems.append("no H1 (main heading)")
    if skips:
        problems.append(f"{len(skips)} skipped level(s): " + "; ".join(skips[:3]))
    # More than one H1 is reported but not warned about: Google has said it's fine.
    if h1_count > 1:
        evidence += f" (Note: {h1_count} H1s; search engines say several H1s are acceptable.)"

    if problems:
        return CheckResult(**common, status=WARN, evidence=evidence + ". Issues: " + "; ".join(problems) + ".")
    return CheckResult(**common, status=PASS, evidence=evidence + ".")


def check_question_headings(fetch: FetchResult, page: PageData | None, site: SiteFiles | None = None) -> CheckResult:
    """Do question-style headings get a direct answer right after them?"""

    common = dict(
        check_id="question_headings",
        name="Question headings are followed by an answer",
        category=CONTENT,
        why_it_matters="People ask AI tools questions. A heading phrased as a question with the answer right below "
                       "it is a common AEO recommendation, but no AI company has confirmed it as a factor.",
        evidence_level=UNCONFIRMED,
    )

    reason = page_not_checkable(fetch, page)
    if reason:
        return CheckResult(**common, status=INFO, evidence=reason)

    questions = [h for h in page.headings if is_question(h.text)]
    if not questions:
        return CheckResult(**common, status=INFO,
                           evidence="No question-style headings. Not every page needs them.")

    unanswered = [h for h in questions if not h.following_text]
    lines = []
    for h in questions[:8]:
        if h.following_text:
            words = len(h.following_text.split())
            lines.append(f'"{h.text[:60]}" -> answered ({words} words follow)')
        else:
            lines.append(f'"{h.text[:60]}" -> NO text before the next heading')
    evidence = f"{len(questions)} question heading(s), {len(unanswered)} without a direct answer.\n" + "\n".join(lines)

    if unanswered:
        return CheckResult(**common, status=WARN, evidence=evidence)
    return CheckResult(**common, status=PASS, evidence=evidence)


def check_content_length(fetch: FetchResult, page: PageData | None, site: SiteFiles | None = None) -> CheckResult:
    """How much main content is there? Reported as a fact only."""

    common = dict(
        check_id="content_length",
        name="Main content length (information only)",
        category=CONTENT,
        why_it_matters="There is no confirmed ideal length for AI answers. The count is shown so you can compare "
                       "pages, not to judge them.",
        evidence_level=UNCONFIRMED,
    )

    reason = page_not_checkable(fetch, page)
    if reason:
        return CheckResult(**common, status=INFO, evidence=reason)

    return CheckResult(**common, status=INFO,
                       evidence=f"{page.main_word_count:,} words in the main content "
                                f"({page.word_count:,} on the whole page, including menus and footers); "
                                f"{len(page.paragraphs)} paragraphs.")


def check_readability(fetch: FetchResult, page: PageData | None, site: SiteFiles | None = None) -> CheckResult:
    """How easy is the text to read? Uses the Flesch Reading Ease formula."""

    common = dict(
        check_id="readability",
        name="Readability (Flesch Reading Ease)",
        category=CONTENT,
        why_it_matters="Clear, plainly written text is easier for people and machines to quote accurately. "
                       "Flesch Reading Ease is a standard formula (higher = easier; 60-70 is plain English).",
        evidence_level=BEST_PRACTICE,
    )

    reason = page_not_checkable(fetch, page)
    if reason:
        return CheckResult(**common, status=INFO, evidence=reason)

    # The formula was designed for English. On other languages its numbers are meaningless.
    if page.lang and not page.lang.lower().startswith("en"):
        return CheckResult(**common, status=INFO,
                           evidence=f'Not scored: the page language is "{page.lang}" and this formula is for English.')

    text = " ".join(page.paragraphs)
    words = len(text.split())
    if words < MIN_WORDS_FOR_READABILITY:
        return CheckResult(**common, status=INFO,
                           evidence=f"Not scored: only {words} words in paragraphs "
                                    f"(the formula needs at least {MIN_WORDS_FOR_READABILITY}).")

    score = round(textstat.flesch_reading_ease(text), 1)
    sentences = max(textstat.sentence_count(text), 1)
    words_per_sentence = round(words / sentences, 1)
    words_per_paragraph = round(words / len(page.paragraphs), 1)

    evidence = (f"Flesch Reading Ease {score} ({_flesch_band(score)}). "
                f"Average {words_per_sentence} words per sentence, {words_per_paragraph} words per paragraph.")

    if score < FLESCH_VERY_DIFFICULT:
        return CheckResult(**common, status=WARN, evidence=evidence)
    return CheckResult(**common, status=PASS, evidence=evidence)


def check_lists_and_tables(fetch: FetchResult, page: PageData | None, site: SiteFiles | None = None) -> CheckResult:
    """Does the main content use lists or tables?"""

    common = dict(
        check_id="lists_and_tables",
        name="Uses lists or tables",
        category=CONTENT,
        why_it_matters="Steps, comparisons and facts laid out as lists or tables are easy to pull out cleanly. "
                       "Commonly recommended, not confirmed as an AI factor.",
        evidence_level=UNCONFIRMED,
    )

    reason = page_not_checkable(fetch, page)
    if reason:
        return CheckResult(**common, status=INFO, evidence=reason)

    evidence = f"{page.list_count} list(s) and {page.table_count} table(s) in the main content."
    if page.list_count or page.table_count:
        return CheckResult(**common, status=PASS, evidence=evidence)
    # INFO, not WARN: plenty of good pages (short answers, stories) don't need them.
    return CheckResult(**common, status=INFO, evidence=evidence + " Not every page needs them.")


def check_trust_signals(fetch: FetchResult, page: PageData | None, site: SiteFiles | None = None) -> CheckResult:
    """Does the page say who wrote it, when, and link to sources?"""

    common = dict(
        check_id="trust_signals",
        name="Author, date and sources",
        category=CONTENT,
        why_it_matters="Google's guidance on helpful content asks 'who created it' and recommends bylines and dates. "
                       "Whether AI answers favor pages with them is not confirmed.",
        evidence_level=BEST_PRACTICE,
    )

    reason = page_not_checkable(fetch, page)
    if reason:
        return CheckResult(**common, status=INFO, evidence=reason)

    sources = page.outbound_hosts
    lines = [
        f"Author: {page.author or 'not found'}",
        f"Published: {page.date_published or 'not found'}",
        f"Updated: {page.date_modified or 'not found'}",
        f"Links to other sites in the main content: {len(sources)}"
        + (f" ({', '.join(sources[:5])}{', ...' if len(sources) > 5 else ''})" if sources else ""),
    ]
    found_both = bool(page.author) and bool(page.date_published or page.date_modified)
    summary = "Author and date found." if found_both else \
        "Author or date not found. This may be fine for homepages, product or service pages."
    evidence = summary + "\n" + "\n".join(lines)

    # INFO rather than WARN when missing: a homepage has no byline, and that's normal.
    return CheckResult(**common, status=PASS if found_both else INFO, evidence=evidence)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def is_question(text: str) -> bool:
    """Does a heading look like a question? Ends with "?" or starts with a question word."""
    text = text.strip().lower()
    if text.endswith("?"):
        return True
    first_word = re.split(r"\W+", text, maxsplit=1)[0] if text else ""
    return first_word in QUESTION_WORDS


def _flesch_band(score: float) -> str:
    """Flesch's own names for each score range."""
    if score >= 90:
        return "very easy"
    if score >= 80:
        return "easy"
    if score >= 70:
        return "fairly easy"
    if score >= 60:
        return "plain English"
    if score >= 50:
        return "fairly difficult"
    if score >= 30:
        return "difficult"
    return "very difficult"
