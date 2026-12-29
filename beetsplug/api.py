import json
import xml.etree.ElementTree as ET
from time import sleep
from urllib import parse, request
from urllib.error import HTTPError

from .book import Book, BookChapters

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


def get_book_info(asin: str, region: str) -> tuple[Book, BookChapters]:
    """Fetch a book and its chapters. The list of chapters is empty if Audnex doesn't have them."""
    book_response = json.loads(make_request(f"{AUDNEX_ENDPOINT}/books/{asin}?region={region}&update=1"))
    book = Book.from_audnex(book_response)
    try:
        chapter_response = json.loads(make_request(f"{AUDNEX_ENDPOINT}/books/{asin}/chapters?region={region}&update=1"))
    except HTTPError as e:
        if e.code != 404:
            raise
        return book, BookChapters([])
    return book, BookChapters.from_audnex(chapter_response)


def get_audible_album_url(asin: str, region: str) -> str:
    return f"https://www.{AUDIBLE_DOMAINS[region]}/pd/{asin}"


def get_audible_album_region(url: str) -> str | None:
    """Get the region of an Audible URL, which may be a bare domain like "audible.com"."""
    host = parse.urlsplit(url if "://" in url else f"//{url}").hostname or ""
    for region, domain in AUDIBLE_DOMAINS.items():
        if host == domain or host.endswith(f".{domain}"):
            return region
    return None


def make_request(url: str) -> bytes | None:
    """Makes a request to the specified url and returns received response
    The request will be retried up to 3 times in case of failure.
    """
    num_retries = 3
    sleep_time = 2
    for n in range(0, num_retries):
        try:
            req = request.Request(
                url,
                headers={
                    # Circumvent audnex's user-agent blocking
                    "User-Agent": USER_AGENT,
                },
            )
            with request.urlopen(req) as response:
                return response.read()
        except HTTPError as e:
            if e.code == 404:
                print(f"Error while requesting {url}: status code {e.code}, {e.reason}")
                raise e
            if e.code == 429:
                reset_seconds = e.headers.get("retry-after")
                if reset_seconds:
                    reset_seconds = int(reset_seconds)
                    print(f"got ratelimited, rate limit resets in {reset_seconds}, updating sleep duration")
                    sleep_time = reset_seconds + 1
            print(f"Error while requesting {url}, attempt {n + 1}/{num_retries}: status code {e.code}, {e.reason}")
            if n < num_retries - 1:
                sleep(sleep_time)
                sleep_time *= n
            else:
                raise e
