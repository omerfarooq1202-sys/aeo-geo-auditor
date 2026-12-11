"""
technical.py: Category A checks. Can crawlers reach and read the page?

Every check is a small function with the same shape:
    input : fetch (facts about the download), page (facts from the HTML),
            site (robots.txt, sitemap and llms.txt downloads; may be None)
    output: one CheckResult (the verdict plus its evidence)

Checks never download anything themselves. That's why we can test them with fake data
and know the right answer in advance.

The AI-crawler (robots.txt) checks live in their own file: crawlers.py.
"""

import re
import xml.etree.ElementTree as ET    # built in: reads XML, the format sitemaps are written in
from urllib.parse import urljoin, urlparse

from auditor.fetcher import FetchResult, SiteFiles
from auditor.parser import detect_bot_check
from auditor.models import (
    BEST_PRACTICE, DOCUMENTED, FAIL, INFO, PASS, TECHNICAL, UNCONFIRMED, WARN,
    CheckResult, PageData,
)

# Below this many words visible WITHOUT running JavaScript, we warn.
# This is our own heuristic, not an official number: 50 words is roughly two sentences,
# so a page under it is close to empty for a crawler that doesn't run JavaScript.
MIN_WORDS_WITHOUT_JS = 50

# Status codes that mean "the server refused THIS visitor" rather than "the page is broken":
# 401 = login required, 403 = forbidden, 418 = "I'm a teapot" (a joke code some sites use to turn
# bots away; found on Stack Overflow in Milestone 8), 429 = too many requests.
# Many sites send these to unfamiliar tools (like ours) while letting known crawlers in,
# so we must not report them as proof that the page is broken for everyone.
REFUSED_CODES = (401, 403, 418, 429)


def page_not_checkable(fetch: FetchResult, page: PageData | None) -> str:
    """
    Checks that read the page's content can only run on a real, successfully loaded page.
    Returns the reason it can't be checked, or "" if it can.
    (This fixes the Milestone 3 problem: a 404 error page's title was being "passed".)
    """
    if fetch.error:
        return "Not checked: the page could not be downloaded."
    if not fetch.ok:
        return f"Not checked: the page returned status {fetch.status_code}, so its content is an error page."
    if page is None:
        return "Not checked: the response was not an HTML page."
    if page.bot_check:
        return "Not checked: the site sent a bot-check page instead of its real content."
    return ""


# ---------------------------------------------------------------------------
# Checks about the download itself
# ---------------------------------------------------------------------------

def check_http_status(fetch: FetchResult, page: PageData | None, site: SiteFiles | None = None) -> CheckResult:
    """Did the server return the page successfully (a 2xx status code)?"""

    # Fill in the parts that are the same whatever the outcome.
    # "**common" below means "unpack these into the CheckResult as named values".
    common = dict(
        check_id="http_status",
        name="Page returns a success status",
        category=TECHNICAL,
        why_it_matters="If the server returns an error or no answer, no crawler (AI or search) can read the page.",
        evidence_level=DOCUMENTED,
    )

    if fetch.error:
        return CheckResult(**common, status=FAIL, evidence=f"No response: {fetch.error}")

    evidence = f"Status code {fetch.status_code} at {fetch.final_url}"
    if fetch.redirects:
        evidence += f" (after {len(fetch.redirects)} redirect(s))"

    if fetch.ok and page is not None and page.bot_check:
        # Found on Reddit: "200 OK", but the page is a "prove you're a browser" screen.
        return CheckResult(**common, status=WARN,
                           evidence=evidence + f'. But the content is a bot-check page (clue found: "{page.bot_check}"), '
                                               "not the real page. Crawlers the site trusts may see the real content; "
                                               "page-content checks below are skipped.")

    if fetch.ok:
        return CheckResult(**common, status=PASS, evidence=evidence)

    if fetch.status_code in REFUSED_CODES:
        return CheckResult(**common, status=WARN,
                           evidence=evidence + ". The server refused our auditor. Sites often block unfamiliar "
                                               "tools while allowing known crawlers, so real AI crawlers may be "
                                               "treated differently. Confirm with Google Search Console or server logs.")
    return CheckResult(**common, status=FAIL, evidence=evidence)


def check_https(fetch: FetchResult, page: PageData | None, site: SiteFiles | None = None) -> CheckResult:
    """Is the final page served over a secure (https://) connection?"""

    common = dict(
        check_id="https",
        name="Page is served over HTTPS",
        category=TECHNICAL,
        why_it_matters="HTTPS is the web standard for secure pages, and Google uses it as a ranking signal. "
                       "Its effect on AI answers specifically has not been confirmed.",
        evidence_level=BEST_PRACTICE,
    )

    if fetch.error or not fetch.final_url:
        return CheckResult(**common, status=INFO, evidence="Not checked: the page could not be downloaded.")

    if fetch.final_url.startswith("https://"):
        evidence = f"Final URL is {fetch.final_url}"
        if fetch.requested_url.startswith("http://"):
            evidence += " (the http:// address correctly redirects to https://)"
        return CheckResult(**common, status=PASS, evidence=evidence)

    return CheckResult(**common, status=FAIL, evidence=f"Final URL is not secure: {fetch.final_url}")


# ---------------------------------------------------------------------------
# Checks about the page's HTML
# ---------------------------------------------------------------------------

def check_title(fetch: FetchResult, page: PageData | None, site: SiteFiles | None = None) -> CheckResult:
    """Does the page have a non-empty <title>?"""

    common = dict(
        check_id="title",
        name="Page has a title",
        category=TECHNICAL,
        why_it_matters="The title is the page's name. Search engines show it in results and it tells "
                       "any machine what the page is about.",
        evidence_level=DOCUMENTED,
    )

    reason = page_not_checkable(fetch, page)
    if reason:
        return CheckResult(**common, status=INFO, evidence=reason)

    if page.title:
        # We report the length as a fact but do NOT judge it: there is no official length rule.
        return CheckResult(**common, status=PASS,
                           evidence=f'Title: "{page.title}" ({len(page.title)} characters)')

    return CheckResult(**common, status=FAIL, evidence="No <title> tag found, or it is empty.")


def check_meta_description(fetch: FetchResult, page: PageData | None, site: SiteFiles | None = None) -> CheckResult:
    """Does the page have a meta description?"""

    common = dict(
        check_id="meta_description",
        name="Page has a meta description",
        category=TECHNICAL,
        why_it_matters="A short summary of the page that search engines may show under the title. "
                       "It's optional, and Google often writes its own snippet instead.",
        evidence_level=BEST_PRACTICE,
    )

    reason = page_not_checkable(fetch, page)
    if reason:
        return CheckResult(**common, status=INFO, evidence=reason)

    if page.meta_description:
        return CheckResult(**common, status=PASS,
                           evidence=f'"{page.meta_description}" ({len(page.meta_description)} characters)')
    # Missing is INFO, not WARN: search engines document it as optional.
    return CheckResult(**common, status=INFO, evidence="No meta description. This is optional.")


def check_language(fetch: FetchResult, page: PageData | None, site: SiteFiles | None = None) -> CheckResult:
    """Does the page declare its language (<html lang="...">)?"""

    common = dict(
        check_id="language",
        name="Page declares its language",
        category=TECHNICAL,
        why_it_matters="Tells machines which language the page is in. Required by the web accessibility standard "
                       "(WCAG 3.1.1); its effect on AI answers is not confirmed.",
        evidence_level=BEST_PRACTICE,
    )

    reason = page_not_checkable(fetch, page)
    if reason:
        return CheckResult(**common, status=INFO, evidence=reason)

    if page.lang:
        return CheckResult(**common, status=PASS, evidence=f'<html lang="{page.lang}">')
    return CheckResult(**common, status=WARN, evidence="The <html> tag has no lang attribute.")


def check_structured_data(fetch: FetchResult, page: PageData | None, site: SiteFiles | None = None) -> CheckResult:
    """Is the page's JSON-LD structured data readable?"""

    common = dict(
        check_id="structured_data",
        name="Structured data (JSON-LD) is valid",
        category=TECHNICAL,
        why_it_matters="Structured data labels what a page is (an article, a product, a business). Search engines "
                       "document its use; a block with a typo can't be read at all. Its effect on AI answers is not confirmed.",
        evidence_level=BEST_PRACTICE,
    )

    reason = page_not_checkable(fetch, page)
    if reason:
        return CheckResult(**common, status=INFO, evidence=reason)

    if not page.json_ld:
        return CheckResult(**common, status=INFO, evidence="No JSON-LD structured data on the page. This is optional.")

    broken = [b for b in page.json_ld if not b.valid]
    types = []
    for block in page.json_ld:
        for t in block.types:
            if t not in types:
                types.append(t)
    summary = f"{len(page.json_ld)} block(s); types found: {', '.join(types) or 'none'}."

    if broken:
        return CheckResult(**common, status=FAIL,
                           evidence=f"{len(broken)} of {len(page.json_ld)} block(s) are broken JSON "
                                    f"(first error: {broken[0].error}). {summary}")
    # Note: we check that it can be READ, not that it follows every schema.org rule.
    # For full validation use Google's Rich Results Test or validator.schema.org.
    return CheckResult(**common, status=PASS, evidence=summary)


def check_indexing_directives(fetch: FetchResult, page: PageData | None, site: SiteFiles | None = None) -> CheckResult:
    """Does the page tell search engines not to index it, or not to quote it?"""

    common = dict(
        check_id="indexing_directives",
        name="Page allows indexing and snippets",
        category=TECHNICAL,
        why_it_matters="Google: to appear in its AI features a page 'must be indexed and eligible to be shown "
                       "in Google Search with a snippet'. Apple says it won't use 'nosnippet' content in AI answers.",
        evidence_level=DOCUMENTED,
    )

    reason = page_not_checkable(fetch, page)
    if reason:
        return CheckResult(**common, status=INFO, evidence=reason)

    # These instructions can be in the HTML (<meta name="robots">) or in a hidden
    # server header called X-Robots-Tag. We check both.
    header = fetch.headers.get("x-robots-tag", "")
    sources = []
    if page.meta_robots:
        sources.append(f'meta robots = "{page.meta_robots}"')
    if header:
        sources.append(f'X-Robots-Tag header = "{header}"')
    combined = f"{page.meta_robots} {header}".lower()

    # Split into separate words, e.g. "noindex, nofollow" -> ["noindex", "nofollow"].
    words = re.split(r"[,\s]+", combined)

    if "noindex" in words or "none" in words:       # "none" means noindex + nofollow
        return CheckResult(**common, status=FAIL,
                           evidence="Page says noindex: " + "; ".join(sources))

    if "nosnippet" in words or re.search(r"max-snippet\s*:\s*0\b", combined):
        return CheckResult(**common, status=WARN,
                           evidence="Page blocks snippets (text quotes): " + "; ".join(sources))

    if sources:
        return CheckResult(**common, status=PASS,
                           evidence="No blocking instructions found. " + "; ".join(sources))
    return CheckResult(**common, status=PASS,
                       evidence="No meta robots tag or X-Robots-Tag header (the default is: index and show snippets).")


def check_canonical(fetch: FetchResult, page: PageData | None, site: SiteFiles | None = None) -> CheckResult:
    """Does the page's canonical tag point to itself?"""

    common = dict(
        check_id="canonical",
        name="Canonical URL is consistent",
        category=TECHNICAL,
        why_it_matters="The canonical tag names the 'official' version of a page. If it points elsewhere, "
                       "search engines may show that other page instead of this one.",
        evidence_level=DOCUMENTED,
    )

    reason = page_not_checkable(fetch, page)
    if reason:
        return CheckResult(**common, status=INFO, evidence=reason)

    if page.canonical_count == 0:
        return CheckResult(**common, status=INFO,
                           evidence="No canonical tag. This is optional; search engines then choose one themselves.")

    # A canonical can be written as a short relative path like "/about".
    # urljoin turns it into a full address using the page's own address as the base.
    addresses = [urljoin(fetch.final_url, href) for href in page.canonical_hrefs] or \
                [urljoin(fetch.final_url, page.canonical)]
    distinct = []
    for address in addresses:
        if not any(_same_page(address, seen) for seen in distinct):
            distinct.append(address)

    if len(distinct) > 1:
        return CheckResult(**common, status=WARN,
                           evidence=f"{page.canonical_count} canonical tags pointing to DIFFERENT addresses: "
                                    f"{', '.join(distinct)}. Conflicting tags may all be ignored.")

    duplicate_note = ""
    if page.canonical_count > 1:
        # Found on BBC News: the same tag written twice. Redundant, but not a conflict.
        duplicate_note = f" ({page.canonical_count} identical tags; redundant but harmless)"

    canonical_full = distinct[0]

    if _same_page(canonical_full, fetch.final_url):
        return CheckResult(**common, status=PASS,
                           evidence=f"Canonical points to this page: {canonical_full}{duplicate_note}")

    return CheckResult(**common, status=WARN,
                       evidence=f"Canonical points to a DIFFERENT address: {canonical_full} "
                                f"(this page is {fetch.final_url}){duplicate_note}")


def check_text_without_javascript(fetch: FetchResult, page: PageData | None, site: SiteFiles | None = None) -> CheckResult:
    """Is the page's text present in the HTML itself, or does it only appear after JavaScript runs?"""

    common = dict(
        check_id="text_without_js",
        name="Text is readable without JavaScript",
        category=TECHNICAL,
        why_it_matters="Independent tests have found that major AI crawlers do not run JavaScript (Google Search does). "
                       "Text that only appears after scripts run may be invisible to them.",
        evidence_level=BEST_PRACTICE,
    )

    reason = page_not_checkable(fetch, page)
    if reason:
        return CheckResult(**common, status=INFO, evidence=reason)

    evidence = f"{page.word_count:,} words in the raw HTML; {page.script_count} script(s) on the page."

    if page.word_count < MIN_WORDS_WITHOUT_JS and page.script_count > 0:
        return CheckResult(**common, status=WARN,
                           evidence=evidence + f" Under {MIN_WORDS_WITHOUT_JS} words with scripts present "
                                               "suggests the content is built by JavaScript.")
    return CheckResult(**common, status=PASS, evidence=evidence)


# ---------------------------------------------------------------------------
# Checks about site-wide files
# ---------------------------------------------------------------------------

def check_sitemap(fetch: FetchResult, page: PageData | None, site: SiteFiles | None = None) -> CheckResult:
    """Does the site have a readable XML sitemap?"""

    common = dict(
        check_id="sitemap",
        name="XML sitemap found and readable",
        category=TECHNICAL,
        why_it_matters="A sitemap lists a site's pages so crawlers can find them. Search engines document it as "
                       "helpful but optional; its effect on AI answers is not confirmed.",
        evidence_level=BEST_PRACTICE,
    )

    if site is None:
        return CheckResult(**common, status=INFO, evidence="Not checked: site files were not downloaded.")

    sitemap = site.sitemap
    where = "listed in robots.txt" if site.sitemap_declared else "default location; robots.txt lists none"
    address = sitemap.final_url or sitemap.requested_url

    if sitemap.status_code in REFUSED_CODES:
        return CheckResult(**common, status=INFO,
                           evidence=f"A sitemap address exists at {address} ({where}) but the server refused "
                                    f"our auditor (status {sitemap.status_code}), so it could not be inspected.")

    if not sitemap.ok:
        problem = sitemap.error or f"status {sitemap.status_code}"
        return CheckResult(**common, status=WARN,
                           evidence=f"No sitemap at {address} ({where}): {problem}.")

    if address.lower().endswith(".gz"):
        return CheckResult(**common, status=INFO,
                           evidence=f"Sitemap found at {address} ({where}) but it is compressed (.gz); not inspected.")

    if "html" in sitemap.content_type.lower() and detect_bot_check(sitemap.html):
        return CheckResult(**common, status=INFO,
                           evidence=f"The server answered {address} ({where}) with a bot-check page, "
                                    "so the sitemap could not be inspected.")

    if sitemap.truncated:
        return CheckResult(**common, status=INFO,
                           evidence=f"Sitemap found at {address} ({where}) but it is over 5 MB; not fully inspected.")

    try:
        # XML is a tree of tags, like HTML. A valid sitemap's top tag is <urlset> (a list of pages)
        # or <sitemapindex> (a list of other sitemaps).
        root = ET.fromstring(sitemap.html.encode("utf-8"))
    except (ET.ParseError, ValueError):
        return CheckResult(**common, status=WARN,
                           evidence=f"File at {address} ({where}) is not valid XML, so it is not a usable sitemap.")

    # Tags in sitemaps carry a long "namespace" prefix like "{http://www.sitemaps.org/...}urlset",
    # so we compare only the end of the name.
    if root.tag.endswith("urlset"):
        kind = "page list"
    elif root.tag.endswith("sitemapindex"):
        kind = "index of other sitemaps"
    else:
        return CheckResult(**common, status=WARN,
                           evidence=f"File at {address} ({where}) is XML but not a sitemap (top tag: {root.tag}).")

    entries = sum(1 for element in root.iter() if element.tag.endswith("loc"))
    return CheckResult(**common, status=PASS,
                       evidence=f"Valid sitemap ({kind}) at {address} ({where}) with {entries:,} entries.")


def check_llms_txt(fetch: FetchResult, page: PageData | None, site: SiteFiles | None = None) -> CheckResult:
    """Does the site have an /llms.txt file? Reported for information only."""

    common = dict(
        check_id="llms_txt",
        name="llms.txt file (information only)",
        category=TECHNICAL,
        why_it_matters="llms.txt is a proposed file that summarizes a site for AI systems. No major AI company "
                       "has confirmed using it, so having it or not is neither good nor bad.",
        evidence_level=UNCONFIRMED,
    )

    if site is None:
        return CheckResult(**common, status=INFO, evidence="Not checked: site files were not downloaded.")

    llms = site.llms
    # Some sites answer EVERY address with a normal web page (a "soft 404").
    # A real llms.txt is plain text, so an HTML answer doesn't count.
    if llms.ok and "html" not in llms.content_type.lower():
        lines = len(llms.html.splitlines())
        return CheckResult(**common, status=INFO, evidence=f"Found at {llms.final_url} ({lines} lines).")

    return CheckResult(**common, status=INFO, evidence="No llms.txt file found.")


def _same_page(a: str, b: str) -> bool:
    """Compare two addresses, ignoring differences that don't change the page (case of host, trailing slash)."""
    def simplify(url: str):
        parts = urlparse(url)
        path = parts.path or "/"
        if path != "/" and path.endswith("/"):
            path = path[:-1]
        return (parts.scheme.lower(), parts.netloc.lower(), path, parts.query)
    return simplify(a) == simplify(b)
