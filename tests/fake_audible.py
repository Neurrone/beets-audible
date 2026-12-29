"""An in-memory stand-in for the Audible, Audnex and cover image servers."""

import io
import json
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse

SEARCH_HOSTS = {"api.audible.com": "us", "api.audible.co.uk": "uk"}


class FakeAudible:
    """Serves registered books by replacing ``urlopen``, so all of the plugin's own code still runs."""

    def __init__(self):
        self._books = {}
        self._chapters = {}
        self._latest = {}
        self._accurate_chapters = {}
        self.chapters_error = None
        self.latest_data_error = None
        self._search_results = []
        self.requests: list[str] = []
        self.searches: list[tuple[str, str]] = []
        self.unexpected: list[str] = []
        self.cover = b"cover image"
        self.goodreads_date = None
        self.goodreads_error = None

    def add_book(
        self,
        asin,
        title,
        *,
        region="us",
        chapters=("Chapter 1",),
        without=(),
        in_search=True,
        latest=None,
        accurate_chapters=True,
        **fields,
    ):
        """Register a book.

        ``chapters`` holds titles, or None for a book without chapter data (Audnex answers 404).
        ``without`` names response fields to leave out.
        ``latest`` holds fields which differ on Audible, and are only returned when asking for the latest data.
        ``in_search=False`` makes the book reachable only by its ASIN.
        """
        book = {
            "asin": asin,
            "title": title,
            "region": region,
            "authors": [{"asin": "A1", "name": "Ann Author"}],
            "narrators": [{"name": "Ned Narrator"}],
            "genres": [
                {"asin": "G1", "name": "Fantasy", "type": "genre"},
                {"asin": "G2", "name": "Epic", "type": "tag"},
            ],
            "description": "A summary.",
            "summary": "<p>A <b>great</b> summary.</p>",
            "formatType": "unabridged",
            "image": "https://img.test/cover.jpg",
            "language": "english",
            "publisherName": "Publisher",
            "releaseDate": "2020-01-02T00:00:00.000Z",
            "runtimeLengthMin": 1,
            **fields,
        }
        for name in without:
            del book[name]
        self._books[region, asin] = book
        self._latest[region, asin] = latest or {}
        self._accurate_chapters[region, asin] = accurate_chapters
        self._chapters[region, asin] = chapters
        if in_search:
            self._search_results.append((region, asin))

    def urlopen(self, request, timeout):
        url = request.full_url
        self.requests.append(url)
        parsed = urlparse(url)
        query = {key: values[0] for key, values in parse_qs(parsed.query).items()}
        if parsed.netloc in SEARCH_HOSTS and parsed.path == "/1.0/catalog/products":
            return self._json(self._search(SEARCH_HOSTS[parsed.netloc], query["keywords"]))
        if parsed.netloc == "api.audnex.us":
            key = (query["region"], parsed.path.split("/")[2])
            latest = {}
            if query.get("update") == "1":
                if self.latest_data_error:
                    raise self.latest_data_error
                latest = self._latest.get(key, {})
            body = self._chapter_info(key) if parsed.path.endswith("/chapters") else self._books.get(key)
            if body is None:
                raise HTTPError(url, 404, "Not Found", {}, io.BytesIO())
            return self._json(body | latest)
        if parsed.netloc == "www.goodreads.com" and self.goodreads_error:
            raise self.goodreads_error
        if parsed.netloc == "www.goodreads.com" and self.goodreads_date:
            return self._goodreads()
        if parsed.netloc == "img.test":
            return io.BytesIO(self.cover)
        self.unexpected.append(url)
        raise AssertionError(f"unexpected request: {url}")

    @staticmethod
    def _json(body):
        return io.BytesIO(json.dumps(body).encode())

    def _goodreads(self):
        year, month, day = self.goodreads_date
        return io.BytesIO(
            f"""<r><search><total-results>1</total-results><results><work>
            <original_publication_year>{year}</original_publication_year>
            <original_publication_month>{month}</original_publication_month>
            <original_publication_day>{day}</original_publication_day>
            <best_book><id>1</id><title>A Book (A Series, #1)</title>
            <author><name>Ann Author</name></author></best_book>
            </work></results></search></r>""".encode()
        )

    def _search(self, region, keywords):
        self.searches.append((region, keywords))
        products = [
            {"asin": asin, "release_date": self._books[book_region, asin]["releaseDate"][:10]}
            for book_region, asin in self._search_results
            if book_region == region
        ]
        return {"products": products}

    def _chapter_info(self, key):
        if self.chapters_error:
            raise self.chapters_error
        titles = self._chapters.get(key)
        if titles is None:
            return None
        return {
            "asin": key[1],
            "region": key[0],
            "brandIntroDurationMs": 0,
            "brandOutroDurationMs": 0,
            "isAccurate": self._accurate_chapters[key],
            "runtimeLengthMs": 1000 * len(titles),
            "runtimeLengthSec": len(titles),
            "chapters": [
                {"title": title, "lengthMs": 1000, "startOffsetMs": 1000 * i, "startOffsetSec": i}
                for i, title in enumerate(titles)
            ],
        }
