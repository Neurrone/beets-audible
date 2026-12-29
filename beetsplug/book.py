"""Models for books and their chapters, independent of where the data came from."""

import re
from dataclasses import dataclass
from datetime import date

from markdownify import markdownify


@dataclass
class Series:
    name: str
    # Some books in a series have no position. Others have one like "8.5" or "1-5".
    position: str | None = None


@dataclass
class Book:
    title: str
    authors: list[str]
    narrators: list[str]
    genres: list[str]
    description: str
    publisher: str
    release_date: date
    language: str
    subtitle: str | None = None
    series: Series | None = None
    # The rest is only known for books from Audible
    asin: str | None = None
    region: str | None = None
    cover_url: str | None = None
    summary_html: str | None = None
    length: float = 0  # in seconds

    @classmethod
    def from_audnex(cls, data: dict) -> "Book":
        """Create a book from the response of Audnex's /books/{asin} endpoint."""
        series = None
        if series_data := data.get("seriesPrimary"):
            position = re.search(r"[\d.\-]+", series_data.get("position") or "")
            series = Series(series_data["name"], position.group(0) if position else None)
        # Remove blank lines from the start and end, as well as whitespace around each line
        description = "\n".join(line.strip() for line in markdownify(data["summary"]).strip().splitlines())
        return cls(
            title=data["title"],
            authors=[author["name"] for author in data["authors"]],
            narrators=[narrator["name"] for narrator in data.get("narrators", [])],
            genres=[genre["name"] for genre in data.get("genres", []) if genre["type"] == "genre"],
            description=description,
            publisher=data["publisherName"],
            release_date=date.fromisoformat(data["releaseDate"][:10]),
            language=data["language"].capitalize(),
            subtitle=data.get("subtitle"),
            series=series,
            asin=data["asin"],
            region=data["region"],
            cover_url=data.get("image"),
            summary_html=data["summary"],
            length=data.get("runtimeLengthMin", 0) * 60,
        )

    @classmethod
    def from_yaml(cls, data: dict) -> "Book":
        """Create a book from the contents of a metadata.yml file."""
        series = None
        if data.get("series"):
            series = Series(data["series"], data.get("seriesPosition"))
        return cls(
            title=data["title"],
            authors=data["authors"],
            narrators=data["narrators"],
            genres=data["genres"],
            description=data["description"],
            publisher=data["publisher"],
            # YAML turns this into a date or datetime, unless it is quoted
            release_date=date.fromisoformat(str(data["releaseDate"])[:10]),
            language=data.get("language", "English"),
            subtitle=data.get("subtitle"),
            series=series,
        )


@dataclass
class Chapter:
    title: str
    length: float  # in seconds


@dataclass
class BookChapters:
    chapters: list[Chapter]
    is_accurate: bool | None = None

    @classmethod
    def from_audnex(cls, data: dict) -> "BookChapters":
        """Create chapters from the response of Audnex's /books/{asin}/chapters endpoint."""
        chapters = [Chapter(chapter["title"], chapter["lengthMs"] / 1000) for chapter in data["chapters"]]
        return cls(chapters, data["isAccurate"])
