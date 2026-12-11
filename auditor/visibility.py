"""
visibility.py: Category C. Do AI engines actually mention or cite the site?

HOW IT WORKS
You ask AI tools (ChatGPT, Perplexity, Gemini, Claude...) real questions your customers might ask,
and record each answer as one row in a CSV file (a spreadsheet saved as plain text).
Start from templates/visibility_log.csv. The columns are:

  date              when you asked, written as YYYY-MM-DD (e.g. 2026-12-11)
  engine            which AI tool, e.g. ChatGPT, Perplexity, Gemini, Claude, Google AI Overview
  prompt            the exact question you asked
  mentioned         yes/no: did the answer NAME your brand or site?
  cited             yes/no: did the answer LINK to your site as a source?
  our_cited_urls    (optional) which of your pages were linked, separated by spaces
  other_cited_urls  (optional) which OTHER sites were linked, separated by spaces
  notes             (optional) anything else

This file reads the log, checks every row, and calculates real rates such as
"cited in 3 of 20 answers". It never guesses: every number comes from your rows.

WHY A RANGE IS SHOWN NEXT TO EACH RATE
AI answers change from one try to the next. With only a few answers recorded,
a rate like "15%" is shaky: try again tomorrow and it could be 5% or 35%.
We show a "likely range" using the Wilson score interval, a standard statistics formula.
The more answers you record, the narrower (more trustworthy) the range becomes.
"""

import csv          # built in: reads CSV spreadsheet files
import math
import sys
from collections import Counter     # built in: counts how often each thing appears
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from auditor.models import INFO, MEASURED, VISIBILITY, WARN, CheckResult

REQUIRED_COLUMNS = ["date", "engine", "prompt", "mentioned", "cited"]
OPTIONAL_COLUMNS = ["our_cited_urls", "other_cited_urls", "notes"]

YES_WORDS = {"yes", "y", "true", "1"}
NO_WORDS = {"no", "n", "false", "0"}

# Below this many answers for one engine, we add a reminder that the numbers are rough.
FEW_ANSWERS = 30


@dataclass
class VisibilityEntry:
    row: int                    # row number in the file (row 1 is the header), for error messages
    day: date
    engine: str
    prompt: str
    mentioned: bool
    cited: bool
    our_cited_urls: list[str] = field(default_factory=list)
    other_cited_urls: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# 1. Reading and checking the log
# ---------------------------------------------------------------------------

def read_log(path: Path) -> tuple[list[VisibilityEntry], list[str]]:
    """
    Read the CSV file. Returns (good entries, problems).
    A row with a problem is skipped and explained; it never silently changes the numbers.
    """
    # "utf-8-sig" also handles the invisible marker Excel adds to the start of CSV files.
    text = Path(path).read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    if not lines:
        return [], ["The file is empty."]

    # Excel in some countries saves CSV files with ";" between columns instead of ",".
    delimiter = ";" if lines[0].count(";") > lines[0].count(",") else ","
    reader = csv.DictReader(lines, delimiter=delimiter)

    columns = [c.strip().lower() for c in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED_COLUMNS if c not in columns]
    if missing:
        return [], [f"Missing column(s): {', '.join(missing)}. Start from templates/visibility_log.csv."]

    entries: list[VisibilityEntry] = []
    problems: list[str] = []

    # enumerate(start=2): the first data row is row 2 in a spreadsheet (row 1 is the header).
    for row_number, raw in enumerate(reader, start=2):
        # A row with too many commas puts its extra values in a list under the key None.
        # We put them back into the notes so nothing is lost, and keep everything else as text.
        extra = raw.pop(None, None)
        # Make column names lowercase and remove spaces around every value.
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        if extra:
            row["notes"] = (row.get("notes", "") + " " + " ".join(extra)).strip()
        if not any(row.values()):
            continue                                    # a completely empty row: ignore it

        entry, problem = _parse_row(row, row_number)
        if problem:
            problems.append(f"Row {row_number}: {problem}")
        else:
            entries.append(entry)

    return entries, problems


def _parse_row(row: dict, row_number: int) -> tuple[VisibilityEntry | None, str]:
    """Turn one row into an entry, or explain what's wrong with it."""
    try:
        day = date.fromisoformat(row["date"])
    except ValueError:
        return None, (f'date "{row["date"]}" must be written as YYYY-MM-DD, e.g. 2026-12-11. '
                      "(Excel sometimes changes dates; format the column as Text.)")

    if not row["engine"]:
        return None, "engine is empty."
    if not row["prompt"]:
        return None, "prompt is empty."

    mentioned = _yes_no(row["mentioned"])
    cited = _yes_no(row["cited"])
    if mentioned is None:
        return None, f'mentioned must be yes or no, not "{row["mentioned"]}".'
    if cited is None:
        return None, f'cited must be yes or no, not "{row["cited"]}".'

    ours = row.get("our_cited_urls", "").split()
    others = row.get("other_cited_urls", "").split()
    if ours and not cited:
        return None, "our_cited_urls lists pages, but cited is \"no\". One of them is a mistake."

    return VisibilityEntry(row=row_number, day=day, engine=row["engine"], prompt=row["prompt"],
                           mentioned=mentioned, cited=cited,
                           our_cited_urls=ours, other_cited_urls=others), ""


def _yes_no(value: str) -> bool | None:
    value = value.lower()
    if value in YES_WORDS:
        return True
    if value in NO_WORDS:
        return False
    return None


# ---------------------------------------------------------------------------
# 2. Calculating
# ---------------------------------------------------------------------------

def wilson_range(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """
    The Wilson score interval: the range the true rate probably lies in (95% confidence).
    z = 1.96 is the standard value for "95% confidence".
    Example: 3 of 20 -> about 5% to 36%.
    """
    if total == 0:
        return 0.0, 0.0
    p = successes / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    half_width = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return max(0.0, centre - half_width), min(1.0, centre + half_width)


def describe_rate(successes: int, total: int) -> str:
    """e.g. "3 of 20 (15%; likely range 5%-36%)"."""
    if total == 0:
        return "0 of 0"
    low, high = wilson_range(successes, total)
    return f"{successes} of {total} ({successes / total:.0%}; likely range {low:.0%}-{high:.0%})"


def domain_of(url: str) -> str:
    """ "https://www.example.com/page" -> "example.com". Also works without "https://"."""
    if "://" not in url:
        url = "https://" + url
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


# ---------------------------------------------------------------------------
# 3. Turning the numbers into report results
# ---------------------------------------------------------------------------

def visibility_results(path: Path) -> list[CheckResult]:
    """Read the log and return Category C results for the report."""
    entries, problems = read_log(path)
    results: list[CheckResult] = []

    def result(check_id: str, name: str, status: str, evidence: str, why: str) -> CheckResult:
        return CheckResult(check_id=check_id, name=name, category=VISIBILITY, status=status,
                           evidence=evidence, why_it_matters=why, evidence_level=MEASURED)

    # Data quality first: if rows were skipped, the reader must know before trusting any number.
    if problems:
        results.append(result(
            "visibility_log_problems", "Rows skipped from the visibility log", WARN,
            f"{len(problems)} row(s) could not be read and are NOT counted below.\n" + "\n".join(problems[:10]),
            "Fix these rows so every answer you recorded is counted.",
        ))

    if not entries:
        results.append(result(
            "visibility_overview", "AI visibility overview", INFO,
            f"No usable rows in {Path(path).name}. Nothing to measure yet.",
            "Category C measures the real outcome: whether AI answers mention or cite the site.",
        ))
        return results

    total = len(entries)
    mentioned = sum(e.mentioned for e in entries)        # True counts as 1, False as 0
    cited = sum(e.cited for e in entries)
    first, last = min(e.day for e in entries), max(e.day for e in entries)
    prompts = len({e.prompt.lower() for e in entries})

    results.append(result(
        "visibility_overview", "AI visibility overview", INFO,
        f"{total} recorded answers to {prompts} different prompts, {first} to {last}.\n"
        f"Mentioned by name: {describe_rate(mentioned, total)}\n"
        f"Cited with a link: {describe_rate(cited, total)}",
        "This is the real outcome: how often AI answers named or linked the site in YOUR recorded tests. "
        "AI answers vary between tries, so the likely range matters as much as the rate.",
    ))

    # Per engine. Group names ignoring upper/lower case ("chatgpt" and "ChatGPT" are the same).
    by_engine: dict[str, list[VisibilityEntry]] = {}
    display_name: dict[str, str] = {}
    for e in entries:
        key = e.engine.lower()
        by_engine.setdefault(key, []).append(e)
        display_name.setdefault(key, e.engine)

    lines = []
    for key, group in sorted(by_engine.items(), key=lambda item: -len(item[1])):
        n = len(group)
        line = (f"{display_name[key]}: mentioned {describe_rate(sum(e.mentioned for e in group), n)}; "
                f"cited {describe_rate(sum(e.cited for e in group), n)}")
        if n < FEW_ANSWERS:
            line += f" [only {n} answers: rough]"
        lines.append(line)
    results.append(result(
        "visibility_by_engine", "AI visibility by engine", INFO,
        f"{len(by_engine)} engine(s).\n" + "\n".join(lines),
        "Each AI engine finds and picks sources differently, so results are shown per engine.",
    ))

    # Which other websites get cited instead? Count each website once per answer.
    competitor_counts = Counter()
    for e in entries:
        for site in {domain_of(u) for u in e.other_cited_urls}:
            competitor_counts[site] += 1
    if competitor_counts:
        top = competitor_counts.most_common(10)
        evidence = (f"{len(competitor_counts)} other website(s) cited across {total} answers. Most cited:\n"
                    + "\n".join(f"{site}: in {count} of {total} answers" for site, count in top))
    else:
        evidence = "No other cited websites recorded (the other_cited_urls column is empty)."
    results.append(result(
        "visibility_other_sources", "Other websites AI engines cite", INFO, evidence,
        "These are the pages AI engines chose instead of, or alongside, yours. Studying them shows what gets cited.",
    ))

    # Which prompts never mention the site? These are the gaps worth working on.
    by_prompt: dict[str, list[VisibilityEntry]] = {}
    for e in entries:
        by_prompt.setdefault(e.prompt, []).append(e)
    never = [p for p, group in by_prompt.items() if not any(e.mentioned or e.cited for e in group)]
    if never:
        evidence = (f"{len(never)} of {len(by_prompt)} prompt(s) never mentioned or cited the site:\n"
                    + "\n".join(f'"{p}"' for p in never[:10]))
    else:
        evidence = f"Every one of the {len(by_prompt)} prompt(s) mentioned or cited the site at least once."
    results.append(result(
        "visibility_gaps", "Prompts where the site never appears", INFO, evidence,
        "Questions where the site is invisible are the clearest opportunities to improve content.",
    ))

    return results


# ---------------------------------------------------------------------------
# 4. Run on its own: python -m auditor.visibility my_log.csv
# ---------------------------------------------------------------------------

def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python -m auditor.visibility <your_log.csv>")
        sys.exit(1)
    path = Path(sys.argv[1])
    if not path.exists():
        print(f"File not found: {path}")
        sys.exit(1)
    for r in visibility_results(path):
        print(f"\n[{r.status.upper()}] {r.name}")
        for line in r.evidence.split("\n"):
            print(f"   {line}")


if __name__ == "__main__":
    main()
