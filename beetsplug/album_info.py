"""Convert books to the metadata objects Beets works with. Nothing here does any IO."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import date

from beets.autotag.hooks import AlbumInfo, TrackInfo

from .api import get_audible_album_url
from .book import Book, Chapter


def strip_series_from_title(book: Book) -> Book:
    """Remove ", Book X" from the end of the title."""
    if not book.series:
        return book
    return replace(book, title=book.title.removesuffix(f", Book {book.series.position}"))


def strip_series_from_subtitle(book: Book) -> Book:
    """Remove a subtitle which only says where the book is in its series, e.g. "Book 1 in Great Series"."""
    subtitle = (book.subtitle or "").lower()
    if book.series and book.series.name.lower() in subtitle and "book" in subtitle:
        return replace(book, subtitle=None)
    return book


def get_album_sort(book: Book) -> str:
    if book.series and book.series.position:
        return f"{book.series.name} {book.series.position} - {book.title}"
    if book.series:
        return f"{book.series.name} - {book.title}"
    if book.subtitle:
        return f"{book.title} - {book.subtitle}"
    return book.title


def build_album_info(
    book: Book,
    tracks: Sequence[Chapter],
    *,
    data_source: str,
    include_narrator_in_artists: bool = True,
    original_date: dict[str, int | None] | None = None,
    **album_fields,
) -> AlbumInfo:
    """Describe a book as an album.

    ``original_date`` may hold the year, month and day the work was first published, if that is known to differ from
    the audiobook's release date. ``album_fields`` are set on the album as they are.
    """
    series_name = series_position = grouping = None
    if book.series:
        series_name, series_position = book.series.name, book.series.position
        if series_position:
            grouping = f"{series_name}, Book #{series_position}"

    common = {
        "artist_id": None,
        "album_sort": get_album_sort(book),
        "grouping": grouping,
        "genres": book.genres,
        "series_name": series_name,
        "series_position": series_position,
        "comments": book.description,
        "data_source": data_source,
        "subtitle": book.subtitle,
        "album_url": get_audible_album_url(book.asin, book.region) if book.asin else None,
        "region": book.region,
    }
    if book.asin:
        common |= {"asin": book.asin, "catalognum": book.asin}
        album_fields |= {"cover_url": book.cover_url, "summary_html": book.summary_html}

    authors = ", ".join(book.authors)
    artists = ", ".join([authors, ", ".join(book.narrators)]) if include_narrator_in_artists else authors
    return AlbumInfo(
        tracks=[
            TrackInfo(
                track_id=None,
                index=index,
                medium=1,
                title=track.title,
                length=track.length,
                artist=artists,
                composers=book.narrators,
                **common,
            )
            for index, track in enumerate(tracks, start=1)
        ],
        album=book.title,
        album_id=book.asin,
        albumtype="audiobook",
        mediums=1,
        artist=authors,
        language=book.language,
        label=book.publisher,
        **_date_fields(book.release_date, original_date),
        **common,
        **album_fields,
    )


def _date_fields(release_date: date, original_date: dict[str, int | None] | None) -> dict[str, int | None]:
    released = {"year": release_date.year, "month": release_date.month, "day": release_date.day}
    original = original_date if original_date and original_date.get("year") else released
    return released | {f"original_{part}": original.get(part) for part in released}
