"""
fetcher.py: the ONLY part of the auditor that talks to the internet.

It downloads the page you asked about, plus three site-wide files:
  - robots.txt : the site's rules for which crawlers may visit which pages
  - a sitemap  : the site's list of pages it wants crawlers to find
  - llms.txt   : a proposed (unconfirmed) file that summarizes a site for AI systems

It records facts about each download. It does not judge anything; that's the job of the checks.
"""

# "import" brings in code from libraries so we can use it.
import time                         # built into Python: measures time
from dataclasses import dataclass, field   # built in: makes simple data containers
from urllib.parse import urlparse   # built in: splits a URL into its parts

import requests                     # the library we installed for downloading pages

from auditor.robots import sitemap_lines


# A User-Agent is the name a program gives to websites when it asks for a page.
# Being honest about who we are is good manners for any crawler.
USER_AGENT = "AEO-GEO-Auditor/0.1 (learning project; single-page audit)"

# How many seconds to wait before giving up on a slow website.
TIMEOUT_SECONDS = 15

# The most we will download from one address: 5 MB. Some sitemaps are enormous,
# and we don't want one file to freeze the tool or fill the memory.
MAX_BYTES = 5 * 1024 * 1024


# A dataclass is a simple container for related values, like a form with named fields.
# Every download produces one FetchResult, whether it worked or not.
@dataclass
class FetchResult:
    requested_url: str                  # the address we were given
    final_url: str = ""                 # the address we ended up at after redirects
    status_code: int | None = None      # e.g. 200 (OK), 404 (not found). None = no answer at all
    elapsed_seconds: float = 0.0        # how long the download took
    content_type: str = ""              # what kind of file came back, e.g. "text/html"
    html: str = ""                      # the downloaded text (named "html" but can be any text file)
    redirects: list[str] = field(default_factory=list)  # every address we passed through
    headers: dict[str, str] = field(default_factory=dict)  # extra info from the server; names in lowercase
    truncated: bool = False             # True if the file was bigger than MAX_BYTES and we stopped early
    error: str = ""                     # filled in only if something went wrong

    # A "property" is a value that is calculated from the other fields when you ask for it.
    @property
    def ok(self) -> bool:
        """True if we got a page back with a 2xx status code (2xx means success)."""
        return self.error == "" and self.status_code is not None and 200 <= self.status_code < 300


@dataclass
class SiteFiles:
    """The site-wide files that sit next to the page."""
    robots: FetchResult                 # the download of /robots.txt
    sitemap: FetchResult                # the download of the sitemap
    sitemap_declared: bool              # True if robots.txt named the sitemap; False if we guessed /sitemap.xml
    llms: FetchResult                   # the download of /llms.txt


def fetch_page(url: str) -> FetchResult:
    """Download one address and return a FetchResult. This function never crashes on bad input."""

    # Many people type "example.com" without "https://". requests needs the full address.
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    result = FetchResult(requested_url=url)

    # "try / except" means: try this; if a specific kind of error happens, handle it calmly
    # instead of crashing the whole program.
    try:
        start = time.perf_counter()     # start the stopwatch
        response = requests.get(
            url,
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT_SECONDS,
            allow_redirects=True,       # follow redirects, like a browser does
            stream=True,                # don't download everything at once; we read it piece by piece
        )

        # Read the body in chunks of 64 KB, stopping if it gets too big.
        chunks: list[bytes] = []
        size = 0
        for chunk in response.iter_content(chunk_size=64 * 1024):
            chunks.append(chunk)
            size += len(chunk)
            if size > MAX_BYTES:
                result.truncated = True
                break
        response.close()
        body = b"".join(chunks)         # glue the chunks back together

        result.elapsed_seconds = round(time.perf_counter() - start, 3)  # stop the stopwatch

    except requests.exceptions.Timeout:
        result.error = f"Timed out after {TIMEOUT_SECONDS} seconds."
        return result
    except requests.exceptions.SSLError:
        result.error = "Security certificate (HTTPS/SSL) problem."
        return result
    except requests.exceptions.ConnectionError:
        result.error = "Could not connect. The site may be down or the address may be wrong."
        return result
    except requests.exceptions.RequestException as problem:
        # RequestException catches every other download problem (for example, an invalid URL).
        result.error = f"Request failed: {problem}"
        return result

    # If we get here, the server answered. (An answer can still be an error page like 404.)
    result.status_code = response.status_code
    result.final_url = response.url
    result.content_type = response.headers.get("Content-Type", "")
    # Header names are case-insensitive on the web, so we store them all in lowercase.
    result.headers = {name.lower(): value for name, value in response.headers.items()}

    # Computers store text as bytes; "decoding" turns the bytes back into letters.
    # If the server says which encoding it used ("charset"), use that; otherwise assume UTF-8,
    # the encoding almost every modern site uses.
    encoding = response.encoding if "charset" in result.content_type.lower() else "utf-8"
    result.html = body.decode(encoding or "utf-8", errors="replace")

    # response.history lists each redirect step in order. We save the addresses.
    result.redirects = [step.url for step in response.history]

    return result


def fetch_site_files(page_url: str) -> SiteFiles:
    """Download robots.txt, the sitemap and llms.txt for the site that page_url belongs to."""

    # The "origin" is the scheme plus the host, e.g. "https://example.com".
    # robots.txt rules apply per origin, so we always look at the root of the same origin.
    parts = urlparse(page_url)
    origin = f"{parts.scheme}://{parts.netloc}"

    robots = fetch_page(origin + "/robots.txt")

    # A robots.txt can name the sitemap's address ("Sitemap: https://..."). If it doesn't,
    # we try the most common default location.
    declared = sitemap_lines(robots.html) if robots.ok else []
    sitemap_url = declared[0] if declared else origin + "/sitemap.xml"
    sitemap = fetch_page(sitemap_url)

    llms = fetch_page(origin + "/llms.txt")

    return SiteFiles(robots=robots, sitemap=sitemap, sitemap_declared=bool(declared), llms=llms)
