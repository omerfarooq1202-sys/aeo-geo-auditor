"""
robots.py: reads robots.txt files and decides whether a crawler may visit a page.

WHAT IS robots.txt?
A plain text file at the root of a site (e.g. https://example.com/robots.txt) that tells
crawlers which pages they may visit. Example:

    User-agent: GPTBot        <- this group of rules is for OpenAI's GPTBot
    Disallow: /               <- it may not visit anything

    User-agent: *             <- "*" means every other crawler
    Disallow: /private/       <- they may not visit pages starting with /private/
    Allow: /private/press/    <- ...except pages starting with /private/press/

WHY WRITE OUR OWN READER?
Python includes one (urllib.robotparser), but it uses "first rule wins". The official
standard, RFC 9309, says the LONGEST matching rule wins. In the example above, for
/private/press/news the built-in reader would say "blocked" while the standard says "allowed".
Accuracy is the whole point of this tool, so we follow the standard.

The rules we implement, all from RFC 9309:
  1. User-agent names are matched ignoring upper/lower case.
  2. If several groups name the same crawler, their rules are combined.
  3. If no group names the crawler, the "*" group is used. If there is none, everything is allowed.
  4. Among the rules that match the page's path, the longest one wins.
  5. If an Allow and a Disallow rule are equally long, Allow wins.
  6. "*" in a path means "any characters"; "$" at the end means "the path must end here".
  7. An empty "Disallow:" line blocks nothing.
  8. Anything after "#" is a comment.
"""

import re                                  # built in: "regular expressions", a mini-language for text patterns
from dataclasses import dataclass, field
from urllib.parse import urlparse


@dataclass
class RobotsRule:
    allow: bool            # True for "Allow:", False for "Disallow:"
    pattern: str           # the path pattern, e.g. "/private/"
    line_number: int       # where it is in the file, so the report can point to it
    line: str              # the original line, shown as evidence


@dataclass
class RobotsGroup:
    agents: list[str] = field(default_factory=list)       # crawler names, stored in lowercase
    rules: list[RobotsRule] = field(default_factory=list)


@dataclass
class RobotsDecision:
    allowed: bool
    rule: RobotsRule | None    # the rule that decided it; None means no rule matched
    group: str                 # which group was used: the crawler's own name, "*", or "" (no group)

    def explain(self) -> str:
        """A short sentence saying why, for the report's evidence."""
        verdict = "allowed" if self.allowed else "BLOCKED"
        if self.rule:
            return f"{verdict} by line {self.rule.line_number}: \"{self.rule.line}\""
        if self.group:
            return f"{verdict} (group \"User-agent: {self.group}\" has no rule matching this page)"
        return f"{verdict} (no rules apply to this crawler)"


def parse_robots(text: str) -> list[RobotsGroup]:
    """Turn the text of a robots.txt file into a list of groups."""
    groups: list[RobotsGroup] = []
    current: RobotsGroup | None = None
    previous_was_agent = False     # consecutive User-agent lines share one group

    # enumerate(..., start=1) gives us each line together with its line number.
    for number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.split("#", 1)[0].strip()     # drop comments and surrounding spaces
        if ":" not in line:
            continue                                  # blank or malformed line: skip it

        key, value = line.split(":", 1)               # split at the FIRST colon only
        key = key.strip().lower()
        value = value.strip()

        if key == "user-agent":
            if current is None or not previous_was_agent:
                current = RobotsGroup()               # start a new group
                groups.append(current)
            current.agents.append(value.lower())
            previous_was_agent = True

        elif key in ("allow", "disallow"):
            previous_was_agent = False
            if current is None:
                continue                              # rules before any User-agent line belong to nobody
            current.rules.append(RobotsRule(
                allow=(key == "allow"), pattern=value,
                line_number=number, line=raw_line.strip(),
            ))

        elif key != "sitemap":
            # Other lines (e.g. Crawl-delay) also end a run of User-agent lines.
            # Sitemap lines are site-wide and don't belong to any group.
            previous_was_agent = False

    return groups


def is_allowed(groups: list[RobotsGroup], crawler: str, url: str) -> RobotsDecision:
    """Decide whether the crawler named `crawler` may visit `url`."""
    crawler = crawler.lower()

    # Rules 1-3: find the groups that apply to this crawler.
    matching = [g for g in groups if crawler in g.agents]
    group_name = crawler
    if not matching:
        matching = [g for g in groups if "*" in g.agents]
        group_name = "*"
    if not matching:
        return RobotsDecision(allowed=True, rule=None, group="")

    rules = [rule for g in matching for rule in g.rules]   # combine all their rules

    # The path we test is everything after the host: "/page?x=1" for "https://site.com/page?x=1".
    parts = urlparse(url)
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query

    # robots.txt itself may always be read.
    if path == "/robots.txt":
        return RobotsDecision(allowed=True, rule=None, group=group_name)

    # Rules 4-7: find the longest matching rule.
    best: RobotsRule | None = None
    for rule in rules:
        if rule.pattern == "":
            continue                                  # rule 7: empty pattern blocks nothing
        if not _path_matches(rule.pattern, path):
            continue
        if (best is None
                or len(rule.pattern) > len(best.pattern)
                or (len(rule.pattern) == len(best.pattern) and rule.allow and not best.allow)):
            best = rule

    allowed = True if best is None else best.allow
    return RobotsDecision(allowed=allowed, rule=best, group=group_name)


def _path_matches(pattern: str, path: str) -> bool:
    """Does a robots.txt pattern like "/private/*.pdf$" match the path?"""
    # Turn the pattern into a regular expression:
    #   re.escape makes every character literal, then we turn "*" back into ".*" (any characters)
    #   and a final "$" back into "end of text".
    regex = re.escape(pattern).replace(r"\*", ".*")
    if regex.endswith(r"\$"):
        regex = regex[:-2] + "$"
    # re.match only checks from the START of the path, which is what robots.txt means.
    return re.match(regex, path) is not None


def sitemap_lines(text: str) -> list[str]:
    """Return every address listed on a "Sitemap:" line."""
    found = []
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if line.lower().startswith("sitemap:"):
            address = line.split(":", 1)[1].strip()   # everything after the first colon
            if address:
                found.append(address)
    return found
