# Validation report

How we checked that the auditor's results are correct, what we found, and what is still unverified.
Tool version 0.1.0, 2026-12-11.

## 1. Automated tests (165)

Every check is tested against small sample files whose correct answers were worked out by hand
(`tests/fixtures/`). Run with `python -m pytest -q`. They cover:

- **The robots.txt standard (RFC 9309):** 19 tests, one per rule (longest match, Allow wins ties, wildcards, case rules, group merging...).
- **Every check's PASS / WARN / FAIL / INFO boundaries**, including edge cases: redirects, 404/500 errors, timeouts,
  missing files, broken JSON-LD, pages built by JavaScript, Excel-style CSV files.
- **Honesty rules** (`tests/test_honesty.py`): every check is documented in METHODOLOGY.md with the same evidence level
  as the code; content checks can never FAIL; there is no "score" anywhere; the same input always gives the same output.
- **Security:** text from audited sites is escaped in the HTML report and the web interface, so a hostile page cannot
  run code in them. The web interface's protections are tested too: secret form token, only-this-computer host check,
  .csv-only uploads up to 1 MB that are deleted after use, and only saved report files can be opened.

## 2. Cross-check against independent methods (10 real sites)

`validation/cross_check.py` measures each fact a second way, with different code, and compares.
Full table: [validation_results.md](validation_results.md).

| Fact | Independent reference | Result |
|---|---|---|
| HTTP status | Python's `urllib` (instead of `requests`) | 10 of 10 agree |
| Title | text pattern | 7 of 7 agree* |
| JSON-LD blocks and validity | text pattern + JSON parser | 7 of 7 agree* |
| Canonical tag count | text pattern | 7 of 7 agree* |
| noindex | text pattern | 7 of 7 agree* |
| robots.txt: 17 crawlers on each site | **Protego** (Scrapy's reader, follows Google's rules) | 153 of 153 decisions agree (9 sites) |
| robots.txt: same | Python's built-in `urllib.robotparser` | 152 of 153; the difference is a known bug in the built-in reader (below) |

\* 3 of the 10 sites (New York Times, Reddit, Stack Overflow) sent a bot-check or refusal page, so page content was
correctly skipped. Stack Overflow's robots.txt was also refused (status 418).

Sites: Wikipedia (SEO article), python.org, GitHub, New York Times, Reddit, BBC News, Google's SEO Starter Guide,
Cloudflare, Stack Overflow, The Guardian.

## 3. Problems found by real-site testing, and fixed

Each one was missed by the sample-file tests, found on a real website, fixed, and then given its own test.

| Found on | Problem | Fix |
|---|---|---|
| example.com 404 page | The error page's title was "passed" | Page-content checks are skipped on non-2xx pages |
| New York Times | A 403 refusal *to our tool* was reported as FAIL | 401/403/418/429 are WARN: "the server refused our auditor" |
| Wikipedia | A sitemap refused with 403 was reported as "No sitemap" | Refused sitemaps are INFO: "could not be inspected" |
| Reddit | "200 OK" bot-check page produced false content results | Bot-check pages are detected and content checks skipped |
| Sample article | A full stop after a link was counted as a word (Wikipedia's whole-page count dropped from 6,326 to 5,781 when fixed) | Words must contain a letter or digit; stray spaces before punctuation removed |
| Wikipedia robots.txt | Python's built-in reader applied the rules for a crawler named "Fetch" to "Meta-ExternalFetcher" (it matches names *inside* other names) | Already avoided: our reader matches whole names, as RFC 9309 requires. Protego agrees. |
| Stack Overflow | robots.txt sent status 418 **with** `Disallow: /`; the tool said "no robots.txt, everything allowed" | Refusals are WARN "could not confirm", and any rules sent along are evaluated and shown |
| BBC News | Two identical canonical tags were called "conflicting" | Only tags pointing to *different* addresses warn |

Earlier manual check (Milestone 4): every robots.txt line the tool quoted for the New York Times was opened by hand and matched.

## 4. Not yet independently verified

Be aware of these when relying on results:

- **Bingbot's documentation:** Bing's help pages are built with JavaScript, so they could not be read directly; the facts
  used come from web search results of Bing's official pages (marked ‡ in METHODOLOGY.md).

- **Word counts and main-content detection:** checked on sample pages only. Real sites vary a lot in how they mark main content.
- **Readability scores:** we trust the `textstat` library's Flesch formula and did not re-derive its numbers.
- **Structured data:** we check that JSON-LD can be *read*, not that it meets Google's rules. For that, paste the URL into
  Google's Rich Results Test (https://search.google.com/test/rich-results) or https://validator.schema.org.
- **What real crawlers see:** the tool sees what sites show *it*. Sites can treat Googlebot or GPTBot differently. Only server
  logs or the AI companies' own tools (e.g. Google Search Console) show what real crawlers receive.
- **Bot-check detection:** based on clues seen on real sites; new kinds of bot-check pages may not be recognized.

## How to repeat this validation

```powershell
pip install -r requirements-dev.txt
python -m pytest -q
python validation/cross_check.py
```
Websites change, so results will differ over time. Re-run after any change to the checks, and investigate every disagreement.
