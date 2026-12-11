"""
Tests for robots.py: our robots.txt reader.

Each test is one rule from the official standard (RFC 9309), with a tiny robots.txt
where we know the correct answer.
"""

from pathlib import Path

from auditor.robots import is_allowed, parse_robots, sitemap_lines

FIXTURES = Path(__file__).parent / "fixtures"
SITE = "https://example.com"


def allowed(robots_text: str, crawler: str, path: str) -> bool:
    """Small helper: is this crawler allowed to visit this path?"""
    return is_allowed(parse_robots(robots_text), crawler, SITE + path).allowed


# ---------- The sample file ----------

def test_sample_file_blocks_gptbot_everywhere():
    text = (FIXTURES / "robots_block_gptbot.txt").read_text(encoding="utf-8")
    assert allowed(text, "GPTBot", "/") is False
    assert allowed(text, "GPTBot", "/blog/post") is False


def test_sample_file_other_crawlers_use_star_group():
    text = (FIXTURES / "robots_block_gptbot.txt").read_text(encoding="utf-8")
    assert allowed(text, "OAI-SearchBot", "/blog/post") is True
    assert allowed(text, "OAI-SearchBot", "/admin/settings") is False
    assert allowed(text, "OAI-SearchBot", "/admin/help/faq") is True   # longer Allow wins


def test_sample_file_sitemap_line_is_found():
    text = (FIXTURES / "robots_block_gptbot.txt").read_text(encoding="utf-8")
    assert sitemap_lines(text) == ["https://example.com/sitemap.xml"]


# ---------- Rules from RFC 9309 ----------

def test_no_robots_rules_means_allowed():
    assert allowed("", "GPTBot", "/") is True


def test_crawler_name_ignores_upper_and_lower_case():
    text = "User-agent: gptbot\nDisallow: /"
    assert allowed(text, "GPTBot", "/") is False


def test_specific_group_beats_star_group():
    # GPTBot has its own group, so the "*" group does not apply to it at all.
    text = "User-agent: *\nDisallow: /\n\nUser-agent: GPTBot\nAllow: /"
    assert allowed(text, "GPTBot", "/page") is True
    assert allowed(text, "ClaudeBot", "/page") is False


def test_groups_for_same_crawler_are_combined():
    text = "User-agent: GPTBot\nDisallow: /a/\n\nUser-agent: GPTBot\nDisallow: /b/"
    assert allowed(text, "GPTBot", "/a/x") is False
    assert allowed(text, "GPTBot", "/b/x") is False
    assert allowed(text, "GPTBot", "/c/x") is True


def test_several_user_agent_lines_share_one_group():
    text = "User-agent: GPTBot\nUser-agent: ClaudeBot\nDisallow: /"
    assert allowed(text, "GPTBot", "/") is False
    assert allowed(text, "ClaudeBot", "/") is False
    assert allowed(text, "PerplexityBot", "/") is True


def test_longest_rule_wins_even_when_listed_second():
    # Python's built-in reader gets this one WRONG (it uses the first matching rule).
    text = "User-agent: *\nDisallow: /\nAllow: /blog/"
    assert allowed(text, "AnyBot", "/blog/post") is True
    assert allowed(text, "AnyBot", "/shop") is False


def test_allow_wins_a_tie():
    text = "User-agent: *\nDisallow: /page\nAllow: /page"
    assert allowed(text, "AnyBot", "/page") is True


def test_empty_disallow_blocks_nothing():
    text = "User-agent: *\nDisallow:"
    assert allowed(text, "AnyBot", "/anything") is True


def test_star_wildcard_in_path():
    text = "User-agent: *\nDisallow: /*.pdf"
    assert allowed(text, "AnyBot", "/files/report.pdf") is False
    assert allowed(text, "AnyBot", "/files/report.html") is True


def test_dollar_means_end_of_path():
    text = "User-agent: *\nDisallow: /*.pdf$"
    assert allowed(text, "AnyBot", "/report.pdf") is False
    assert allowed(text, "AnyBot", "/report.pdf?download=1") is True   # doesn't END in .pdf


def test_paths_are_case_sensitive():
    text = "User-agent: *\nDisallow: /Private/"
    assert allowed(text, "AnyBot", "/Private/x") is False
    assert allowed(text, "AnyBot", "/private/x") is True


def test_query_string_is_part_of_the_path():
    text = "User-agent: *\nDisallow: /search?q="
    assert allowed(text, "AnyBot", "/search?q=tea") is False
    assert allowed(text, "AnyBot", "/search") is True


def test_comments_are_ignored():
    text = "User-agent: * # everyone\nDisallow: /secret/ # keep out"
    assert allowed(text, "AnyBot", "/secret/x") is False
    assert allowed(text, "AnyBot", "/public") is True


def test_rules_before_any_user_agent_are_ignored():
    text = "Disallow: /\nUser-agent: *\nAllow: /"
    assert allowed(text, "AnyBot", "/page") is True


def test_robots_txt_itself_is_always_allowed():
    text = "User-agent: *\nDisallow: /"
    assert allowed(text, "AnyBot", "/robots.txt") is True


def test_decision_points_to_the_deciding_line():
    groups = parse_robots("User-agent: *\nAllow: /\nDisallow: /admin/")
    decision = is_allowed(groups, "AnyBot", SITE + "/admin/x")
    assert decision.allowed is False
    assert decision.rule.line_number == 3
    assert "line 3" in decision.explain()
