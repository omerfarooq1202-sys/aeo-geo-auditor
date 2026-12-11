# AEO/GEO Auditor

Checks how ready a web page is to be read and cited by AI answer engines.
It reports measurable facts and the evidence behind each result. It does not give a made-up overall score.

Results come in three separate categories that are never mixed:
- **A. Technical access**: can crawlers reach and read the page? (robots.txt, status, indexing, sitemap...)
- **B. Content structure (heuristic)**: is the content easy to quote? Rules of thumb, never failures.
- **C. AI visibility (measured)**: do AI engines actually cite the site? (coming in Milestone 7)

## Setup (once per PowerShell window)
```powershell
cd "C:\Users\Asus\Documents\Umer\Claude Projects\aeo-auditor"
.venv\Scripts\Activate.ps1
```
First time only: `pip install -r requirements.txt`.
If activation is blocked: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` (once).

## Use the web interface (easiest)
```powershell
python -m auditor.web
```
Then open **http://127.0.0.1:8000** in your browser, type a website address and click **Audit**.
You can also upload your AI visibility log there, and see all past audits.
It runs only on your computer: nobody else can reach it. Press `Ctrl+C` in PowerShell to stop it.

## Or run an audit from the terminal
```powershell
python -m auditor.main example.com
```
Each audit saves two files in `reports/`:
- `<site>_<date>_<time>.html`: the report for people. Open it with `start "<path>"`.
- `<site>_<date>_<time>.json`: the same data for computers, used later to compare audits.

## Measure AI visibility (category C)
1. Copy `templates/visibility_log.csv` to a name of your own, e.g. `my_site_log.csv`.
2. Ask AI tools real questions and add one row per answer:

| Column | What to write |
|---|---|
| date | `2026-12-11` (always YYYY-MM-DD) |
| engine | ChatGPT, Perplexity, Gemini, Claude, Google AI Overview... |
| prompt | the exact question |
| mentioned | yes / no: did the answer name your brand or site? |
| cited | yes / no: did it link to your site? |
| our_cited_urls | optional: your pages it linked, separated by spaces |
| other_cited_urls | optional: other sites it linked, separated by spaces |
| notes | optional |

3. See the results on their own: `python -m auditor.visibility my_site_log.csv`
   or inside a full audit: `python -m auditor.main yoursite.com --visibility my_site_log.csv`

Each rate comes with a "likely range" (Wilson 95% interval). Few answers means a wide range: record more for firmer numbers.

## Run the tests
```powershell
python -m pytest -q
```

## How we know it's accurate
- `docs/METHODOLOGY.md`: exactly how every check works, its rules and its evidence level, with sources.
- `docs/VALIDATION.md`: how the results were checked against independent tools on 10 real websites, what was found and fixed, and what is not yet verified.

## Project layout
| Path | What it does |
|---|---|
| `auditor/fetcher.py` | Downloads the page, robots.txt, sitemap and llms.txt (the only part that uses the internet) |
| `auditor/parser.py` | Reads the HTML into facts |
| `auditor/robots.py` | robots.txt reader following RFC 9309 |
| `auditor/checks/` | The checks: `technical.py`, `crawlers.py` (category A), `content.py` (category B) |
| `auditor/report.py` | Terminal, JSON and HTML output |
| `auditor/audit.py` | Runs one complete audit (shared by the terminal and the web interface) |
| `auditor/web.py` | The local web interface (Flask) |
| `templates/web/index.html` | Layout of the web interface's home page |
| `data/ai_crawlers.json` | Known AI crawlers, with links to each vendor's documentation |
| `templates/report.html` | Layout of the HTML report |
| `tests/` | Automated tests and sample pages |

## License
MIT. See [LICENSE](LICENSE). Built while learning Claude Code.
