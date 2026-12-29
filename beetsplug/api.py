import json
import xml.etree.ElementTree as ET
from http.client import HTTPException
from time import sleep
from urllib import parse, request
from urllib.error import HTTPError

from beets import logging

from .book import Book, BookChapters

log = logging.getLogger("beets.audible")

TIMEOUT = 30  # seconds
AUDIBLE_ENDPOINTS = {
    "au": "https://api.audible.com.au/1.0/catalog/products",
    "ca": "https://api.audible.ca/1.0/catalog/products",
    "de": "https://api.audible.de/1.0/catalog/products",
    "es": "https://api.audible.es/1.0/catalog/products",
    "fr": "https://api.audible.fr/1.0/catalog/products",
    "in": "https://api.audible.in/1.0/catalog/products",
    "it": "https://api.audible.it/1.0/catalog/products",
    "jp": "https://api.audible.co.jp/1.0/catalog/products",
    "us": "https://api.audible.com/1.0/catalog/products",
    "uk": "https://api.audible.co.uk/1.0/catalog/products",
}
AUDIBLE_REGIONS = tuple(AUDIBLE_ENDPOINTS)
# e.g. "uk" -> "audible.co.uk"
AUDIBLE_DOMAINS = {
    region: parse.urlsplit(endpoint).netloc.removeprefix("api.") for region, endpoint in AUDIBLE_ENDPOINTS.items()
}
AUDNEX_ENDPOINT = "https://api.audnex.us"
GOODREADS_ENDPOINT = "https://www.goodreads.com/search/index.xml"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_9_3) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/"
    "35.0.1916.47 Safari/537.36"
)


def search_audible(keywords: str, region: str) -> dict:
    params = {
        "response_groups": "contributors,product_attrs,product_desc,product_extended_attrs,series",
        "num_results": 10,
        "products_sort_by": "Relevance",
        "keywords": keywords,
    }
    query = parse.urlencode(params)
    response = json.loads(make_request(f"{AUDIBLE_ENDPOINTS[region]}?{query}"))
    return response


def search_goodreads(api_key: str, keywords: str) -> ET.Element:
    params = {"key": api_key, "q": keywords}
    query = parse.urlencode(params)
    url = f"{GOODREADS_ENDPOINT}?{query}"
    return ET.fromstring(make_request(url))


def get_book_info(asin: str, region: str, *, fetch_latest: bool = False) -> tuple[Book, BookChapters]:
    """Fetch a book and its chapters. The list of chapters is empty if Audnex doesn't have them.

    If ``fetch_latest`` is set, ask Audnex to check Audible for newer data. Its saved copy is used if this fails.
    """
    if fetch_latest:
        try:
            return _request_book(asin, f"region={region}&update=1", num_attempts=1)
        except Exception as e:
            log.warning("Could not get the latest data for {}, using the copy saved by Audnex: {!r}", asin, e)
    return _request_book(asin, f"region={region}")


def _request_book(asin: str, query: str, *, num_attempts: int = 3) -> tuple[Book, BookChapters]:
    url = f"{AUDNEX_ENDPOINT}/books/{asin}"
    book = Book.from_audnex(json.loads(make_request(f"{url}?{query}", num_attempts=num_attempts)))
    try:
        chapters = json.loads(make_request(f"{url}/chapters?{query}", num_attempts=num_attempts))
    except HTTPError as e:
        if e.code != 404:
            raise
        return book, BookChapters([])
    return book, BookChapters.from_audnex(chapters)


def get_audible_album_url(asin: str, region: str) -> str:
    return f"https://www.{AUDIBLE_DOMAINS[region]}/pd/{asin}"


def get_audible_album_region(url: str) -> str | None:
    """Get the region of an Audible URL, which may be a bare domain like "audible.com"."""
    try:
        host = parse.urlsplit(url if "://" in url else f"//{url}").hostname or ""
    except ValueError:  # not a valid URL
        return None
    for region, domain in AUDIBLE_DOMAINS.items():
        if host == domain or host.endswith(f".{domain}"):
            return region
    return None


def make_request(url: str, *, num_attempts: int = 3) -> bytes:
    """Request a url and return the response, trying again in case of failure."""
    sleep_time = 2
    # Circumvent audnex's user-agent blocking
    req = request.Request(url, headers={"User-Agent": USER_AGENT})
    attempt = 1
    while True:
        try:
            with request.urlopen(req, timeout=TIMEOUT) as response:
                return response.read()
        except (OSError, HTTPException) as e:  # OSError includes HTTPError, URLError and timeouts
            if isinstance(e, HTTPError):
                e.close()  # it holds the connection open
            if isinstance(e, HTTPError) and e.code < 500 and e.code != 429:
                raise  # trying again wouldn't help
            # Leave out the query, which may contain the Goodreads API key
            log.warning("Error while requesting {}, attempt {}/{}: {}", url.partition("?")[0], attempt, num_attempts, e)
            if attempt == num_attempts:
                raise
            if isinstance(e, HTTPError) and e.code == 429 and (reset_seconds := e.headers.get("retry-after")):
                log.warning("Got ratelimited, rate limit resets in {} seconds", reset_seconds)
                sleep_time = int(reset_seconds) + 1
        sleep(sleep_time)
        sleep_time *= 2
        attempt += 1
