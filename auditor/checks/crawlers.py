"""
crawlers.py: Category A checks about AI crawlers and robots.txt.

The crawler list lives in data/ai_crawlers.json, so it can be updated without touching code.
Crawlers are split into three groups (see that file), and each group gets its own check,
because blocking them means very different things:

  answer   -> blocking hides the site from AI search answers      -> FAIL if blocked
  user     -> fetches on a person's request; may ignore robots.txt -> WARN if blocked
  training -> blocking is a legitimate business choice             -> INFO only, never a failure
"""

import json
from pathlib import Path

from auditor.fetcher import FetchResult, SiteFiles
from auditor.models import (
    DOCUMENTED, FAIL, INFO, PASS, TECHNICAL, UNCONFIRMED, WARN,
    CheckResult, PageData,
)
from auditor.checks.technical import REFUSED_CODES
from auditor.robots import is_allowed, parse_robots

# The data file is two folders up from this one: auditor/checks/ -> auditor/ -> project root.
CRAWLERS_FILE = Path(__file__).parents[2] / "data" / "ai_crawlers.json"


def load_crawlers() -> list[dict]:
    """Read the list of known AI crawlers from the data file."""
    with open(CRAWLERS_FILE, encoding="utf-8") as file:
        return json.load(file)["crawlers"]


def robots_state(site: SiteFiles | None) -> tuple[str, str, list]:
    """
    Work out what the robots.txt download means, following RFC 9309.
    Returns (state, explanation, groups), where state is one of:
      "missing"     - 4xx answer: the standard says crawlers may access everything
      "refused"     - 401/403/418/429: the server refused OUR tool, so we can't know what real crawlers get
      "unreachable" - 5xx answer or no answer: the standard says crawlers MUST assume everything is blocked
      "found"       - a robots.txt to read
    """
    robots = site.robots
    if robots.error:
        return "unreachable", f"robots.txt could not be downloaded ({robots.error})", []
    if robots.status_code >= 500:
        return "unreachable", f"robots.txt returned server error {robots.status_code}", []
    if robots.status_code in REFUSED_CODES:
        # Found on Stack Overflow: status 418, but WITH rules blocking everything.
        # Treating this as "no robots.txt, everything allowed" (the standard's 4xx rule) would be
        # the opposite of what the site told us. We report the refusal and read any rules sent along.
        return ("refused",
                f"robots.txt refused our auditor (status {robots.status_code}), so the rules real crawlers "
                f"see could not be confirmed", parse_robots(robots.html))
    if robots.status_code >= 400:
        return "missing", f"No robots.txt (status {robots.status_code}): crawlers may access everything", []
    return "found", f"robots.txt found at {robots.final_url}", parse_robots(robots.html)


def _crawler_check(fetch: FetchResult, site: SiteFiles | None, group: str, common: dict,
                   status_if_blocked: str) -> CheckResult:
    """Shared logic for the three crawler checks: test every crawler in one group."""

    # The information-only check (training) never passes or fails; it always reports INFO.
    information_only = status_if_blocked == INFO
    status_if_allowed = INFO if information_only else PASS

    if site is None or fetch.error:
        return CheckResult(**common, status=INFO, evidence="Not checked: the page could not be downloaded.")

    state, explanation, groups = robots_state(site)

    if state == "unreachable":
        # RFC 9309 says crawlers must then assume they are blocked from everything.
        return CheckResult(**common, status=INFO if information_only else WARN,
                           evidence=f"{explanation}. Under the robots.txt standard, crawlers must then "
                                    f"assume the whole site is blocked.")
    if state == "missing":
        return CheckResult(**common, status=status_if_allowed, evidence=explanation + ".")

    # Test each crawler in this group against the page's address.
    crawlers = [c for c in load_crawlers() if c["group"] == group]
    lines = []
    blocked = []
    for crawler in crawlers:
        decision = is_allowed(groups, crawler["token"], fetch.final_url)
        lines.append(f"{crawler['token']} ({crawler['company']}): {decision.explain()}")
        if not decision.allowed:
            blocked.append(crawler["token"])

    if state == "refused":
        # We can't confirm anything, so never PASS or FAIL. Show what the refusal's own text says, if anything.
        if groups:
            evidence = (f"{explanation}. The text sent with the refusal would block "
                        f"{len(blocked)} of {len(crawlers)}:\n" + "\n".join(lines))
        else:
            evidence = f"{explanation}."
        return CheckResult(**common, status=INFO if information_only else WARN, evidence=evidence)

    summary = f"{explanation}. {len(blocked)} of {len(crawlers)} blocked for this page."
    evidence = summary + "\n" + "\n".join(lines)

    if blocked:
        return CheckResult(**common, status=status_if_blocked, evidence=evidence)
    return CheckResult(**common, status=status_if_allowed, evidence=evidence)


def check_ai_answer_crawlers(fetch: FetchResult, page: PageData | None, site: SiteFiles | None = None) -> CheckResult:
    """Can the crawlers that power AI search answers visit this page?"""
    common = dict(
        check_id="robots_answer_crawlers",
        name="AI search crawlers are allowed (robots.txt)",
        category=TECHNICAL,
        why_it_matters="These crawlers find pages to show or cite in AI answers. Their companies document that "
                       "blocking them removes or reduces a site's visibility. Note: firewalls can also block "
                       "crawlers, and this check cannot see that.",
        evidence_level=DOCUMENTED,
    )
    return _crawler_check(fetch, site, "answer", common, status_if_blocked=FAIL)


def check_ai_user_fetchers(fetch: FetchResult, page: PageData | None, site: SiteFiles | None = None) -> CheckResult:
    """Can the fetchers that open a page on a person's request visit this page?"""
    common = dict(
        check_id="robots_user_fetchers",
        name="AI user-request fetchers are allowed (robots.txt)",
        category=TECHNICAL,
        why_it_matters="These open a page when a person asks an AI about it. Anthropic says blocking its fetcher "
                       "may reduce visibility; OpenAI, Perplexity and Meta say theirs may not follow robots.txt.",
        evidence_level=DOCUMENTED,
    )
    return _crawler_check(fetch, site, "user", common, status_if_blocked=WARN)


def check_ai_training_crawlers(fetch: FetchResult, page: PageData | None, site: SiteFiles | None = None) -> CheckResult:
    """Which AI training crawlers may visit this page? Information only."""
    common = dict(
        check_id="robots_training_crawlers",
        name="AI training crawlers (information only)",
        category=TECHNICAL,
        why_it_matters="These collect content to train AI models. Blocking them is a legitimate choice; whether "
                       "it affects how often AI answers mention a site has not been confirmed.",
        evidence_level=UNCONFIRMED,
    )
    return _crawler_check(fetch, site, "training", common, status_if_blocked=INFO)
