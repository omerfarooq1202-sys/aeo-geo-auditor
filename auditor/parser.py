"""
parser.py: turns raw HTML (one big block of code) into tidy PageData.

Like fetcher.py, it only collects facts. It does not judge whether they are good or bad.
It never touches the internet: you give it HTML text and it gives back PageData.
That makes it easy to test with sample pages saved on disk.
"""

import json     # built into Python: reads JSON, the format structured data is written in
import re       # built into Python: text patterns
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup   # the HTML-reading library ("bs4" is BeautifulSoup version 4)

from auditor.models import Heading, JsonLdBlock, PageData


# Tags whose contents are code or styling, not words a person reads.
# We remove them before counting words.
NON_VISIBLE_TAGS = ["script", "style", "noscript", "template", "svg", "head"]

# Parts of a page that are usually the same on every page (menus, headers, footers, sidebars).
# We remove them to find the MAIN content. (Not <form>: some sites wrap their whole page in one.)
PAGE_FURNITURE_TAGS = ["nav", "header", "footer", "aside"]

HEADING_TAGS = ["h1", "h2", "h3", "h4", "h5", "h6"]

# Clues that a page is a "prove you're a browser" screen rather than real content.
# Found by looking at real bot-check pages (Reddit's uses "requestSubmit" to auto-send a form).
# They only count on pages with very few words, so a normal article mentioning "captcha" is safe.
BOT_CHECK_CLUES = [
    "captcha",
    "challenge-platform",
    "cf-chl",
    "just a moment...",
    "checking your browser",
    "verify you are human",
    "are you a robot",
    "enable javascript and cookies to continue",
    "requestsubmit",
]
BOT_CHECK_MAX_WORDS = 50


def parse_html(html: str, url: str) -> PageData:
    """Read an HTML page and return the facts we care about."""

    # BeautifulSoup turns the HTML text into a "tree" we can search,
    # like a family tree of tags: <html> contains <body>, which contains <h1>, and so on.
    soup = BeautifulSoup(html, "html.parser")

    page = PageData(url=url)

    # --- Title: the text in <title>...</title> ---
    if soup.title and soup.title.string:
        page.title = soup.title.string.strip()   # .strip() removes spaces at both ends

    # --- Meta tags: <meta name="description" content="..."> and <meta name="robots" ...> ---
    page.meta_description = _meta_content(soup, "description")
    page.meta_robots = _meta_content(soup, "robots")

    # --- Canonical: <link rel="canonical" href="..."> ---
    canonical_tags = soup.find_all("link", rel="canonical")
    page.canonical_count = len(canonical_tags)
    page.canonical_hrefs = [t["href"].strip() for t in canonical_tags if t.get("href")]
    if canonical_tags and canonical_tags[0].get("href"):
        page.canonical = canonical_tags[0]["href"].strip()

    # --- Scripts that run code (JSON-LD is data, not code, so we leave it out) ---
    page.script_count = sum(
        1 for tag in soup.find_all("script")
        if tag.get("type", "").lower() != "application/ld+json"
    )

    # --- Language: <html lang="en"> ---
    if soup.html and soup.html.get("lang"):
        page.lang = soup.html["lang"].strip()

    # --- Headings: every <h1> to <h6>, in order, plus what comes right after each one ---
    for tag in soup.find_all(HEADING_TAGS):
        level = int(tag.name[1])            # "h2" -> the character "2" -> the number 2
        text = tag.get_text(" ", strip=True)
        page.headings.append(Heading(level=level, text=text, following_text=_text_after(tag)))

    # --- Structured data: <script type="application/ld+json"> ... </script> ---
    for tag in soup.find_all("script", type="application/ld+json"):
        page.json_ld.append(_parse_json_ld(tag.string or ""))

    # --- Visible text and word count (the WHOLE page, as a crawler without JavaScript sees it) ---
    # We make a separate copy so removing tags here doesn't affect anything above.
    text_soup = BeautifulSoup(html, "html.parser")
    for tag in text_soup.find_all(NON_VISIBLE_TAGS):
        tag.decompose()                     # "decompose" = delete this tag and everything inside it
    page.visible_text = clean_text(text_soup.get_text(" ", strip=True))
    page.word_count = count_words(page.visible_text)

    # --- Is this a bot-check page? ---
    page.bot_check = detect_bot_check(html, page.word_count)

    # --- The main content and its structure ---
    _read_main_content(html, url, page)

    # --- Trust signals ---
    _read_author_and_dates(soup, page)

    return page


def clean_text(text: str) -> str:
    """
    Remove the stray space that appears before punctuation when text is joined across tags.
    Example: '<a>a journal review</a>.' becomes "a journal review ." -> "a journal review."
    """
    return re.sub(r"\s+([.,;:!?)])", r"\1", text)


def count_words(text: str) -> int:
    """Count words. A 'word' must contain at least one letter or digit, so a lone "." or "-" doesn't count."""
    return sum(1 for piece in text.split() if any(ch.isalnum() for ch in piece))


def detect_bot_check(html: str, word_count: int | None = None) -> str:
    """Return the clue if this looks like a bot-check page, or "" if it looks normal."""
    if word_count is None:
        text_soup = BeautifulSoup(html, "html.parser")
        for tag in text_soup.find_all(NON_VISIBLE_TAGS):
            tag.decompose()
        word_count = count_words(text_soup.get_text(" ", strip=True))
    if word_count >= BOT_CHECK_MAX_WORDS:
        return ""
    lowered = html.lower()
    for clue in BOT_CHECK_CLUES:
        if clue in lowered:
            return clue
    return ""


# Functions starting with "_" are helpers meant for use inside this file only.

def _meta_content(soup: BeautifulSoup, name: str) -> str:
    """Find <meta name="..."> (ignoring upper/lower case) and return its content."""
    for tag in soup.find_all("meta"):
        if tag.get("name", "").lower() == name:
            return tag.get("content", "").strip()
    return ""


def _meta_property(soup: BeautifulSoup, prop: str) -> str:
    """Find <meta property="..."> (used by Open Graph tags like article:published_time)."""
    for tag in soup.find_all("meta"):
        if tag.get("property", "").lower() == prop:
            return tag.get("content", "").strip()
    return ""


def _text_after(heading_tag) -> str:
    """
    The text of the first paragraph, list or table after a heading.
    If another heading comes first, the heading has no direct answer, so we return "".
    """
    following = heading_tag.find_next(["p", "ul", "ol", "table"] + HEADING_TAGS)
    if following is None or following.name in HEADING_TAGS:
        return ""
    return clean_text(following.get_text(" ", strip=True))


def _read_main_content(html: str, url: str, page: PageData) -> None:
    """Find the main content and measure its paragraphs, lists, tables and outbound links."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all(NON_VISIBLE_TAGS):
        tag.decompose()

    # Prefer the tags that exist to mark main content; otherwise use the whole body.
    main = soup.find("main") or soup.find("article") or soup.body or soup
    for tag in main.find_all(PAGE_FURNITURE_TAGS):
        tag.decompose()

    page.main_word_count = count_words(main.get_text(" ", strip=True))

    for p in main.find_all("p"):
        text = clean_text(p.get_text(" ", strip=True))
        if text:
            page.paragraphs.append(text)

    # A "list" here means a real list: 2 or more items. Menus were removed above.
    page.list_count = sum(1 for lst in main.find_all(["ul", "ol"])
                          if len(lst.find_all("li", recursive=False)) >= 2)
    page.table_count = len(main.find_all("table"))

    # Outbound links: links from the main content to OTHER websites (e.g. sources).
    own_host = _bare_host(url)
    hosts = []
    for link in main.find_all("a", href=True):
        full = urljoin(url, link["href"])
        if not full.startswith(("http://", "https://")):
            continue                       # skip mailto:, tel:, javascript: and so on
        host = _bare_host(full)
        if host and host != own_host and host not in hosts:
            hosts.append(host)
    page.outbound_hosts = hosts


def _bare_host(url: str) -> str:
    """The host without "www.", so www.example.com and example.com count as the same site."""
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def _read_author_and_dates(soup: BeautifulSoup, page: PageData) -> None:
    """Look for an author and publish/update dates in the places sites commonly put them."""

    # Author: in order of how explicit the signal is.
    names = []
    for block in page.json_ld:
        if block.valid:
            names += [_name_of(value) for value in _find_key(block.data, "author")]
    names = [n for n in names if n]
    if names:
        page.author = f'structured data author: "{names[0]}"'
    elif _meta_content(soup, "author"):
        page.author = f'meta author: "{_meta_content(soup, "author")}"'
    elif soup.find("a", rel="author"):
        page.author = f'author link: "{soup.find("a", rel="author").get_text(" ", strip=True)}"'
    elif soup.find(attrs={"itemprop": "author"}):
        page.author = f'itemprop author: "{soup.find(attrs={"itemprop": "author"}).get_text(" ", strip=True)}"'

    # Dates: structured data first, then Open Graph meta tags, then a <time> tag.
    for block in page.json_ld:
        if block.valid:
            page.date_published = page.date_published or _first_text(_find_key(block.data, "datePublished"))
            page.date_modified = page.date_modified or _first_text(_find_key(block.data, "dateModified"))
    page.date_published = page.date_published or _meta_property(soup, "article:published_time")
    page.date_modified = page.date_modified or _meta_property(soup, "article:modified_time")
    if not page.date_published:
        time_tag = soup.find("time", datetime=True)
        if time_tag:
            page.date_published = time_tag["datetime"].strip()


def _find_key(data, key: str) -> list:
    """Collect every value stored under `key` anywhere inside nested JSON (recursion again)."""
    found = []
    if isinstance(data, list):
        for item in data:
            found += _find_key(item, key)
    elif isinstance(data, dict):
        for k, value in data.items():
            if k == key:
                found += value if isinstance(value, list) else [value]
            else:
                found += _find_key(value, key)
    return found


def _name_of(value) -> str:
    """An author can be written as a plain name or as {"@type": "Person", "name": "..."}."""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict) and isinstance(value.get("name"), str):
        return value["name"].strip()
    return ""


def _first_text(values: list) -> str:
    for value in values:
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _parse_json_ld(raw: str) -> JsonLdBlock:
    """Try to read one JSON-LD block and list the schema.org types it declares."""
    raw = raw.strip()
    try:
        data = json.loads(raw)              # turn the text into Python lists and dictionaries
    except json.JSONDecodeError as problem:
        # Broken JSON is a real, common problem. We record it instead of crashing.
        return JsonLdBlock(raw=raw, valid=False, error=str(problem))

    types: list[str] = []
    _collect_types(data, types)
    return JsonLdBlock(raw=raw, valid=True, types=types, data=data)


def _collect_types(data, types: list[str]) -> None:
    """
    Walk through the JSON and collect every "@type" value.

    JSON-LD can be a single object, a list of objects, or an object holding an "@graph" list,
    and objects can contain other objects. This function calls itself to look inside
    every level. That's called "recursion".
    """
    if isinstance(data, list):
        for item in data:
            _collect_types(item, types)
    elif isinstance(data, dict):
        found = data.get("@type")
        if isinstance(found, str):
            types.append(found)
        elif isinstance(found, list):
            types.extend(t for t in found if isinstance(t, str))
        for value in data.values():
            _collect_types(value, types)
