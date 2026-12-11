"""
models.py: the "forms" (data containers) that the parts of the auditor pass to each other.

PageData holds everything the parser found on a page.
CheckResult holds the verdict of one check.
"""

from dataclasses import dataclass, field


# --- The allowed values for a check's status ---
# Keeping them as named constants (capital letters = "don't change this") prevents typos
# like "Pass" vs "pass" in different files.
PASS = "pass"   # the measured fact meets the rule
WARN = "warn"   # worth a look, but not clearly broken
FAIL = "fail"   # the measured fact breaks the rule
INFO = "info"   # just a fact to report, or the check could not run

# --- The three categories from the plan. The tool never mixes them into one number. ---
TECHNICAL = "A. Technical access"
CONTENT = "B. Content structure (heuristic)"
VISIBILITY = "C. AI visibility (measured)"

# --- How strong is the evidence that this check matters? ---
# Every check must declare one, so the report never overstates what we know.
DOCUMENTED = "documented"       # stated in public docs from search/AI vendors or web standards
BEST_PRACTICE = "best practice" # widely recommended, but not confirmed to affect AI answers
UNCONFIRMED = "unconfirmed"     # a proposal or theory with no vendor confirmation yet
MEASURED = "measured outcome"   # category C: not a factor that might matter, but the result itself


@dataclass
class CheckResult:
    check_id: str          # short permanent name, e.g. "http_status"; links to METHODOLOGY.md
    name: str              # human-friendly name shown in reports
    category: str          # TECHNICAL, CONTENT or VISIBILITY
    status: str            # PASS, WARN, FAIL or INFO
    evidence: str          # the exact fact we measured, so anyone can verify the verdict
    why_it_matters: str    # one plain-language sentence
    evidence_level: str    # DOCUMENTED, BEST_PRACTICE or UNCONFIRMED


@dataclass
class Heading:
    level: int      # 1 for <h1>, 2 for <h2>, and so on
    text: str       # the words inside the heading
    following_text: str = ""   # the first paragraph, list or table right after it ("" if another heading comes first)


@dataclass
class JsonLdBlock:
    raw: str                                     # the text exactly as it appeared on the page
    valid: bool                                  # did it parse as correct JSON?
    types: list[str] = field(default_factory=list)  # schema.org types, e.g. ["Article"]
    error: str = ""                              # why it failed to parse, if it did
    data: object = None                          # the parsed contents, used to look up author and dates


@dataclass
class PageData:
    url: str
    title: str = ""
    meta_description: str = ""
    meta_robots: str = ""          # e.g. "noindex, nofollow"; empty if the tag is missing
    canonical: str = ""            # the page's "official" address, if declared
    canonical_count: int = 0       # how many canonical tags exist
    canonical_hrefs: list[str] = field(default_factory=list)   # the address in each canonical tag
    script_count: int = 0          # how many <script> tags run code (JSON-LD data blocks not counted)
    lang: str = ""                 # language from <html lang="...">, e.g. "en"
    headings: list[Heading] = field(default_factory=list)
    json_ld: list[JsonLdBlock] = field(default_factory=list)
    visible_text: str = ""         # the readable words, with code and styling removed
    word_count: int = 0

    # Set if the page looks like a "prove you're a browser" screen instead of real content.
    # Holds the clue we found (e.g. "captcha"); "" means it looks like a normal page.
    bot_check: str = ""

    # --- The MAIN content: the page minus menus, headers, footers and sidebars ---
    main_word_count: int = 0
    paragraphs: list[str] = field(default_factory=list)   # text of each <p> in the main content
    list_count: int = 0            # bulleted/numbered lists with 2+ items
    table_count: int = 0
    outbound_hosts: list[str] = field(default_factory=list)  # other websites linked from the main content

    # --- Trust signals: who wrote it and when ---
    author: str = ""               # where we found an author, e.g. 'meta author: "Sam Lee"'
    date_published: str = ""
    date_modified: str = ""
