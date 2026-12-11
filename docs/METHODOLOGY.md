# Methodology

How every check in the AEO/GEO Auditor works, what it can and cannot tell you, and how strong
the evidence is that it matters. Tool version 0.2.0 (checks unchanged since 0.1.0). Last reviewed 2026-12-11.

## Principles

1. **Measured facts only.** Every result shows the evidence it is based on, so anyone can verify it.
2. **No overall score.** No AI company publishes how it chooses sources, so a combined number would be invented.
3. **Three categories, never mixed:**
   - **A. Technical access**: can crawlers reach and read the page? Mostly yes/no facts.
   - **B. Content structure (heuristic)**: rules of thumb about how quotable the content is. These never FAIL.
   - **C. AI visibility (measured)**: how often AI answers actually mention or cite the site, from answers you record.
4. **Every check declares an evidence level**, meaning how strong the evidence is that it matters for AI answers:
   - `documented`: stated in public documentation from search or AI companies, or in a web standard.
   - `best practice`: widely recommended, but not confirmed to affect AI answers.
   - `unconfirmed`: a proposal or common advice with no company confirmation.
   - `measured outcome`: not a factor but the result itself (category C).
5. **When the tool cannot know, it says "Not checked" (INFO)** instead of guessing.

## Statuses

| Status | Meaning |
|---|---|
| PASS | The measured fact meets the rule. |
| WARN | Worth a look; not clearly broken, or the tool could not confirm. |
| FAIL | The measured fact breaks a rule with documented consequences. Only category A can fail. |
| INFO | A fact to report, or the check could not run (the evidence says why). |

## When page-content checks are skipped

Checks that read the page's HTML report INFO "Not checked" when:
- the page could not be downloaded;
- the status code is not 2xx, because the content is an error page (found in testing: a 404 page's title was being judged);
- the response is not HTML;
- the page is a **bot-check page**: fewer than 50 visible words **and** one of these clues in the HTML:
  `captcha`, `challenge-platform`, `cf-chl`, `just a moment...`, `checking your browser`, `verify you are human`,
  `are you a robot`, `enable javascript and cookies to continue`, `requestsubmit`
  (found in testing: Reddit answered "200 OK" with a page that auto-submits a form via `requestSubmit`).

---

## A. Technical access

### `http_status`: Page returns a success status
- **Measures:** the HTTP status code after following redirects (the requests library, 15-second timeout, honest User-Agent `AEO-GEO-Auditor/0.1`).
- **PASS:** 200-299. **FAIL:** other codes, or no response. **WARN:** 401, 403, 418 or 429 (the server refused *this tool*;
  sites often block unfamiliar tools while allowing known crawlers), or a 2xx bot-check page.
- **Evidence level:** documented. A page that does not load cannot be read by any crawler.

### `https`: Page is served over HTTPS
- **Measures:** whether the final URL starts with `https://`. Notes when `http://` correctly redirects.
- **PASS:** https. **FAIL:** http. **INFO:** download failed.
- **Evidence level:** best practice. Google uses HTTPS as a ranking signal [S1]; no AI company has said it matters for AI answers.

### `robots_answer_crawlers`: AI search crawlers are allowed (robots.txt)
- **Measures:** for each "answer" crawler in `data/ai_crawlers.json` (OAI-SearchBot, Claude-SearchBot, PerplexityBot,
  Googlebot, bingbot, Applebot, Meta-WebIndexer), whether robots.txt allows the audited URL. Evidence names the deciding line.
- **robots.txt reader:** `auditor/robots.py`, following RFC 9309 [S2]: case-insensitive exact matching of the crawler
  name; groups for the same crawler are combined; fallback to `*`; **longest matching rule wins**; Allow wins a tie;
  `*` and `$` wildcards; empty `Disallow:` blocks nothing.
- **robots.txt download outcome (RFC 9309):** 4xx means no rules, so everything is allowed (PASS). 5xx or no response
  means crawlers must assume everything is blocked (WARN). **Exception:** 401, 403, 418 or 429 mean the server refused
  *this tool*, so the rules real crawlers see cannot be confirmed (WARN). Any rules sent with the refusal are evaluated
  and shown. (Found during validation: Stack Overflow answers status 418 together with `Disallow: /`.)
- **PASS:** none blocked. **FAIL:** any blocked.
- **Evidence level:** documented. OpenAI: sites opted out of OAI-SearchBot "will not be shown in ChatGPT search answers" [S3].
  Anthropic: blocking Claude-SearchBot "may reduce your site's visibility" [S4]. Perplexity [S5], Google [S6], Apple [S7], Meta [S8],
  Microsoft: blocking Bingbot can keep content out of Copilot grounding results [S21].
- **Cannot see:** firewalls or CDN rules that block crawlers regardless of robots.txt, or sites that show crawlers a different robots.txt.

### `robots_user_fetchers`: AI user-request fetchers are allowed (robots.txt)
- **Measures:** the same robots.txt test for ChatGPT-User, Claude-User, Perplexity-User and Meta-ExternalFetcher.
- **PASS:** none blocked. **WARN:** any blocked. Not FAIL, because OpenAI, Perplexity and Meta document that these
  fetchers may not follow robots.txt [S3][S5][S8].
- **Evidence level:** documented [S4].

### `robots_training_crawlers`: AI training crawlers (information only)
- **Measures:** the same test for GPTBot, ClaudeBot, Google-Extended, Applebot-Extended, CCBot and meta-externalagent.
- **Always INFO.** Blocking training is a legitimate business choice, not an error.
- **Evidence level:** unconfirmed. Whether blocking training affects how often AI answers mention a site is not established.
  Google-Extended does not control Google Search; Googlebot does [S6]. Blocking Applebot-Extended keeps pages in Apple search [S7].

### `indexing_directives`: Page allows indexing and snippets
- **Measures:** `<meta name="robots">` and the `X-Robots-Tag` HTTP header.
- **FAIL:** `noindex` or `none`. **WARN:** `nosnippet` or `max-snippet:0`. **PASS:** otherwise.
- **Evidence level:** documented. Google: to appear in its AI features a page "must be indexed and eligible to be shown in
  Google Search with a snippet" [S9]. Apple will not use `nosnippet` content in AI answers [S7].
- **Limitation:** crawler-specific meta tags (e.g. `<meta name="googlebot">`) are not read yet. Header directives aimed at one
  crawler (e.g. `googlebot: noindex`) are treated as applying generally; the evidence shows the full text.

### `canonical`: Canonical URL is consistent
- **Measures:** `<link rel="canonical">`, resolved against the page URL, compared ignoring host case and a trailing slash.
- **PASS:** points to this page (several identical tags are noted as redundant, not as a conflict; found on BBC News).
  **WARN:** points elsewhere, or several tags pointing to different addresses. **INFO:** none (optional) [S10].
- **Evidence level:** documented [S10].

### `text_without_js`: Text is readable without JavaScript
- **Measures:** visible words in the raw HTML (scripts, styles and `<head>` removed) and the number of code scripts
  (JSON-LD excluded).
- **WARN:** fewer than 50 words **and** at least one script. 50 words (about two sentences) is **our own threshold**, chosen
  to flag near-empty pages; it is not an official number. **PASS:** otherwise.
- **Evidence level:** best practice. Independent tests have reported that major AI crawlers do not run JavaScript [S11];
  the AI companies do not document this either way. Google Search does render JavaScript.

### `title`: Page has a title
- **PASS:** non-empty `<title>`; its length is reported but **not judged** (there is no official length rule).
  **FAIL:** missing or empty.
- **Evidence level:** documented [S12].

### `meta_description`: Page has a meta description
- **PASS:** present. **INFO:** missing (optional; Google often writes its own snippet) [S12].
- **Evidence level:** best practice.

### `language`: Page declares its language
- **PASS:** `<html lang>` present. **WARN:** missing (required by WCAG 3.1.1 [S13]).
- **Evidence level:** best practice; effect on AI answers not confirmed.

### `structured_data`: Structured data (JSON-LD) is valid
- **Measures:** each `<script type="application/ld+json">` block: whether it parses as JSON, and the schema.org `@type`s inside.
- **FAIL:** any block is broken JSON (it cannot be read at all). **PASS:** all blocks parse. **INFO:** none (optional).
- **Limitation:** checks that the data can be *read*, not that it follows every schema.org or Google rule. For full validation
  use Google's Rich Results Test or validator.schema.org.
- **Evidence level:** best practice [S14]; effect on AI answers not confirmed.

### `sitemap`: XML sitemap found and readable
- **Measures:** the first `Sitemap:` address in robots.txt, otherwise `/sitemap.xml`. Valid if it parses as XML with a
  `<urlset>` or `<sitemapindex>` root; reports the number of `<loc>` entries.
- **PASS:** valid. **WARN:** missing or not a sitemap. **INFO:** refused (401/403/429), bot-check page, compressed `.gz`,
  or over 5 MB (not inspected).
- **Evidence level:** best practice. Search engines describe sitemaps as helpful but optional [S15].

### `llms_txt`: llms.txt file (information only)
- **Measures:** whether `/llms.txt` returns 2xx with a non-HTML content type (HTML answers are treated as "soft 404" pages).
- **Always INFO.**
- **Evidence level:** unconfirmed. A proposed format [S16]; no major AI company has confirmed using it.

---

## B. Content structure (heuristic)

All category B checks are rules of thumb. They never FAIL. "Main content" means `<main>`, else `<article>`, else `<body>`,
with `<nav>`, `<header>`, `<footer>` and `<aside>` removed. A word must contain a letter or digit (found in testing:
a full stop after a link was being counted as a word).

### `heading_structure`: Headings form a clear outline
- **WARN:** no headings, no H1, or a skipped level going down (e.g. H2 then H4; going back up is normal). Several H1s are
  noted but not warned about (search engines have said several H1s are acceptable).
- **Evidence level:** best practice. The W3C accessibility tutorials recommend not skipping heading ranks [S17].

### `question_headings`: Question headings are followed by an answer
- **Question heading:** ends with `?`, or starts with how / what / why / when / where / who / which. Words like "do", "can",
  "will" are excluded at the start ("Do more with less" is not a question).
- **Answered:** the next paragraph, list or table comes before the next heading.
- **PASS:** all answered. **WARN:** any unanswered. **INFO:** no question headings.
- **Evidence level:** unconfirmed. Common AEO advice; no AI company has confirmed it.

### `content_length`: Main content length (information only)
- **Always INFO:** words in the main content and on the whole page, and the paragraph count. There is no confirmed ideal length.
- **Evidence level:** unconfirmed.

### `readability`: Readability (Flesch Reading Ease)
- **Measures:** Flesch Reading Ease [S18] on the text of the main content's paragraphs (textstat library); average words per
  sentence and per paragraph.
- **INFO (not scored):** page language is not English, or fewer than 100 words of paragraph text (**our own cutoff**: the
  formula is unreliable on very short text).
- **WARN:** score below 30, Flesch's "very difficult" band. **PASS:** otherwise; the band name is shown.
- **Evidence level:** best practice.

### `lists_and_tables`: Uses lists or tables
- **Counts** lists with two or more direct items, and tables, in the main content.
- **PASS:** at least one. **INFO:** none (not every page needs them).
- **Evidence level:** unconfirmed.

### `trust_signals`: Author, date and sources
- **Author:** JSON-LD `author`, then `<meta name="author">`, then `<a rel="author">`, then `itemprop="author"`.
  **Dates:** JSON-LD `datePublished`/`dateModified`, then `article:published_time`/`article:modified_time` meta tags,
  then the first `<time datetime>`. **Sources:** other websites linked from the main content.
- **PASS:** author and a date found. **INFO:** otherwise (normal for homepages and product pages).
- **Evidence level:** best practice. Google's guidance on helpful content discusses who created content, bylines and dates [S19].

---

## C. AI visibility (measured)

Source: a CSV log you fill in by hand (`templates/visibility_log.csv`), one row per AI answer. See README for the columns.

### `visibility_log_problems`: Rows skipped from the visibility log
- **WARN** when any row cannot be read (bad date, yes/no value, empty engine or prompt, or a cited page with `cited = no`).
  Listed first, so nobody trusts the numbers without knowing some rows were not counted.

### `visibility_overview`: AI visibility overview
- Number of answers, distinct prompts and date range; **mentioned** and **cited** rates.
- Every rate is shown as "k of n (rate; likely range low-high)". The range is the **Wilson score interval** at 95%
  confidence [S20]. It is wide when there are few answers and narrows as more are recorded.

### `visibility_by_engine`: AI visibility by engine
- The same rates per engine (names grouped ignoring upper/lower case). Engines with fewer than 30 answers are marked "rough".

### `visibility_other_sources`: Other websites AI engines cite
- Domains from `other_cited_urls` (ignoring `www.`), each counted once per answer, top 10.

### `visibility_gaps`: Prompts where the site never appears
- Prompts where no recorded answer mentioned or cited the site.

All category C results are INFO (or WARN for data problems) with evidence level `measured outcome`.

**Limitations:** results describe *your recorded tests*, not all users. AI answers vary with time, location, account,
conversation history and wording. Use the same prompts on a regular schedule, in fresh conversations.

---

## Sources

† = read and checked during development on 2026-12-11. ‡ = found through web search on 2026-12-11; the page itself
could not be read (it is built with JavaScript), so the facts come from the search results. Others are standard references.

- [S1] Google Search Central, "HTTPS as a ranking signal" (2014). https://developers.google.com/search/blog/2014/08/https-as-ranking-signal
- [S2] † RFC 9309, Robots Exclusion Protocol. https://www.rfc-editor.org/rfc/rfc9309.html
- [S3] † OpenAI crawlers. https://developers.openai.com/api/docs/bots
- [S4] † Anthropic crawlers. https://support.claude.com/en/articles/8896518-does-anthropic-crawl-data-from-the-web-and-how-can-site-owners-block-the-crawler
- [S5] † Perplexity crawlers. https://docs.perplexity.ai/guides/bots
- [S6] † Google common crawlers (Googlebot, Google-Extended). https://developers.google.com/search/docs/crawling-indexing/google-common-crawlers
- [S7] † Apple: About Applebot. https://support.apple.com/en-us/119829
- [S8] † Meta web crawlers. https://developers.facebook.com/docs/sharing/webmasters/web-crawlers
- [S9] † Google: AI features and your website. https://developers.google.com/search/docs/appearance/ai-features
- [S10] Google: canonical URLs. https://developers.google.com/search/docs/crawling-indexing/consolidate-duplicate-urls
- [S11] Vercel, "The rise of the AI crawler" (2024). https://vercel.com/blog/the-rise-of-the-ai-crawler
- [S12] Google: title links and snippets. https://developers.google.com/search/docs/appearance/title-link and https://developers.google.com/search/docs/appearance/snippet
- [S13] W3C, WCAG 2.2 Success Criterion 3.1.1 Language of Page. https://www.w3.org/WAI/WCAG22/Understanding/language-of-page
- [S14] Google: introduction to structured data. https://developers.google.com/search/docs/appearance/structured-data/intro-structured-data
- [S15] Google: sitemaps overview. https://developers.google.com/search/docs/crawling-indexing/sitemaps/overview
- [S16] llms.txt proposal. https://llmstxt.org
- [S17] W3C WAI, Headings tutorial. https://www.w3.org/WAI/tutorials/page-structure/headings/
- [S18] Flesch, R. (1948). "A new readability yardstick." Journal of Applied Psychology, 32(3), 221-233.
- [S19] Google: creating helpful, reliable, people-first content. https://developers.google.com/search/docs/fundamentals/creating-helpful-content
- [S20] Wilson, E. B. (1927). "Probable inference, the law of succession, and statistical inference." Journal of the American Statistical Association, 22(158), 209-212.
- [S21] ‡ Bing Webmaster Guidelines (crawling, Copilot grounding). https://www.bing.com/webmasters/help/webmaster-guidelines-30fba23a
  and "Which crawlers does Bing use?" https://www.bing.com/webmasters/help/which-crawlers-does-bing-use-8c184ec0
