"""
The list of every check the auditor runs, in order.

To add a new check later: write the function, then add its name to ALL_CHECKS.
Keep each category's checks together so the report groups them correctly.
"""

from auditor.checks.content import (
    check_content_length, check_heading_structure, check_lists_and_tables,
    check_question_headings, check_readability, check_trust_signals,
)
from auditor.checks.crawlers import (
    check_ai_answer_crawlers, check_ai_training_crawlers, check_ai_user_fetchers,
)
from auditor.checks.technical import (
    check_canonical, check_http_status, check_https, check_indexing_directives, check_language,
    check_llms_txt, check_meta_description, check_sitemap, check_structured_data,
    check_text_without_javascript, check_title,
)
from auditor.fetcher import FetchResult, SiteFiles
from auditor.models import CheckResult, PageData

# In Python a function is a value too, so we can keep functions in a list.
ALL_CHECKS = [
    # ===== A. Technical access =====
    # Can the page be reached at all?
    check_http_status,
    check_https,
    # Are AI crawlers allowed in?
    check_ai_answer_crawlers,
    check_ai_user_fetchers,
    check_ai_training_crawlers,
    # Does the page allow itself to be indexed and quoted?
    check_indexing_directives,
    check_canonical,
    # Can a crawler read and understand it?
    check_text_without_javascript,
    check_title,
    check_meta_description,
    check_language,
    check_structured_data,
    # Site-wide files
    check_sitemap,
    check_llms_txt,

    # ===== B. Content structure (heuristic) =====
    check_heading_structure,
    check_question_headings,
    check_content_length,
    check_readability,
    check_lists_and_tables,
    check_trust_signals,
]


def run_all_checks(fetch: FetchResult, page: PageData | None, site: SiteFiles | None = None) -> list[CheckResult]:
    """Run every check and collect the results in a list."""
    return [check(fetch, page, site) for check in ALL_CHECKS]
