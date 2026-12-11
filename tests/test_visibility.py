"""
Tests for visibility.py (Category C).

The sample log tests/fixtures/visibility_sample.csv was made up for testing. Answers worked out by hand:
  - 12 data rows; rows 9, 10 and 13 are deliberately broken -> 9 usable answers, 3 problems
  - Mentioned: rows 2, 3, 6, 7, 11 -> 5 of 9.   Cited: rows 2, 7, 11 -> 3 of 9
  - 3 different prompts, from 2026-12-01 to 2026-12-03
  - Engines: ChatGPT 3 (one typed "chatgpt"), Perplexity 3, Claude 2, Gemini 1
  - ChatGPT: mentioned 2 of 3, cited 1 of 3
  - Other websites: wikipedia.org in 4 answers, teaforum.example.net in 2
  - Prompts never mentioning or citing the site: "how long to steep green tea", "can you reuse tea leaves"
"""

from pathlib import Path

import pytest

from auditor.models import FAIL, INFO, MEASURED, VISIBILITY, WARN
from auditor.visibility import describe_rate, domain_of, read_log, visibility_results, wilson_range

SAMPLE = Path(__file__).parent / "fixtures" / "visibility_sample.csv"


def results_by_id():
    return {r.check_id: r for r in visibility_results(SAMPLE)}


# ---------- Reading the log ----------

def test_good_rows_are_read_and_bad_rows_explained():
    entries, problems = read_log(SAMPLE)
    assert len(entries) == 9
    assert len(problems) == 3
    assert problems[0].startswith("Row 9: date")
    assert problems[1].startswith("Row 10: cited must be yes or no")
    assert problems[2].startswith("Row 13: our_cited_urls lists pages")


def test_missing_columns_are_reported(tmp_path):
    log = tmp_path / "log.csv"
    log.write_text("date,engine,prompt\n2026-12-01,ChatGPT,hello\n", encoding="utf-8")
    entries, problems = read_log(log)
    assert entries == []
    assert "mentioned" in problems[0] and "cited" in problems[0]


def test_excel_style_file_with_semicolons_and_marker(tmp_path):
    # Excel in many countries saves ";"-separated files that start with an invisible marker.
    log = tmp_path / "log.csv"
    log.write_text("﻿date;engine;prompt;mentioned;cited\n2026-12-01;ChatGPT;hello;YES;No\n",
                   encoding="utf-8")
    entries, problems = read_log(log)
    assert problems == []
    assert entries[0].mentioned is True and entries[0].cited is False


def test_extra_commas_do_not_crash(tmp_path):
    log = tmp_path / "log.csv"
    log.write_text("date,engine,prompt,mentioned,cited,our_cited_urls,other_cited_urls,notes\n"
                   "2026-12-01,ChatGPT,hello,yes,no,,,a note, with a comma\n", encoding="utf-8")
    entries, problems = read_log(log)
    assert problems == []
    assert len(entries) == 1


def test_empty_file(tmp_path):
    log = tmp_path / "log.csv"
    log.write_text("", encoding="utf-8")
    entries, problems = read_log(log)
    assert entries == [] and problems == ["The file is empty."]


# ---------- The maths ----------

def test_wilson_range_matches_hand_calculation():
    low, high = wilson_range(3, 20)          # worked out by hand: about 5.2% to 36.0%
    assert low == pytest.approx(0.0524, abs=0.001)
    assert high == pytest.approx(0.3604, abs=0.001)


def test_more_answers_give_a_narrower_range():
    low_small, high_small = wilson_range(3, 20)
    low_big, high_big = wilson_range(30, 200)      # same 15% rate, 10 times more answers
    assert (high_big - low_big) < (high_small - low_small)


def test_range_edge_cases():
    assert wilson_range(0, 0) == (0.0, 0.0)
    low, high = wilson_range(0, 10)
    assert low == 0.0 and high > 0.2           # zero of 10 does NOT prove the true rate is zero
    low, high = wilson_range(10, 10)
    assert high == pytest.approx(1.0) and low < 0.8


def test_describe_rate():
    assert describe_rate(3, 20) == "3 of 20 (15%; likely range 5%-36%)"


def test_domain_of():
    assert domain_of("https://www.Wikipedia.org/wiki/Tea") == "wikipedia.org"
    assert domain_of("tea.example.com/guide") == "tea.example.com"


# ---------- The report results ----------

def test_problems_come_first_as_a_warning():
    results = visibility_results(SAMPLE)
    assert results[0].check_id == "visibility_log_problems"
    assert results[0].status == WARN
    assert "NOT counted" in results[0].evidence


def test_overview_numbers():
    overview = results_by_id()["visibility_overview"]
    assert "9 recorded answers to 3 different prompts, 2026-12-01 to 2026-12-03" in overview.evidence
    assert "Mentioned by name: 5 of 9" in overview.evidence
    assert "Cited with a link: 3 of 9" in overview.evidence


def test_engines_are_grouped_ignoring_case():
    by_engine = results_by_id()["visibility_by_engine"]
    assert "4 engine(s)" in by_engine.evidence
    assert "ChatGPT: mentioned 2 of 3" in by_engine.evidence
    assert "cited 1 of 3" in by_engine.evidence
    assert "chatgpt:" not in by_engine.evidence              # merged, not listed twice
    assert "[only 3 answers: rough]" in by_engine.evidence


def test_other_cited_websites():
    others = results_by_id()["visibility_other_sources"]
    assert "wikipedia.org: in 4 of 9 answers" in others.evidence
    assert "teaforum.example.net: in 2 of 9 answers" in others.evidence


def test_gap_prompts():
    gaps = results_by_id()["visibility_gaps"]
    assert "2 of 3 prompt(s) never mentioned or cited the site" in gaps.evidence
    assert '"how long to steep green tea"' in gaps.evidence
    assert '"can you reuse tea leaves"' in gaps.evidence


def test_visibility_results_are_measured_and_never_fail():
    for r in visibility_results(SAMPLE):
        assert r.category == VISIBILITY
        assert r.evidence_level == MEASURED
        assert r.status in (INFO, WARN)
        assert r.status != FAIL


def test_empty_template_gives_a_friendly_message():
    template = Path(__file__).parents[1] / "templates" / "visibility_log.csv"
    results = visibility_results(template)
    assert len(results) == 1
    assert results[0].status == INFO
    assert "Nothing to measure yet" in results[0].evidence
