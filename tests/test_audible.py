from unittest.mock import Mock

import pytest
from beets.autotag.hooks import AlbumInfo, TrackInfo
from beets.importer import ImportTask
from beets.library import Item

from beetsplug.audible import Audible


@pytest.fixture(scope="module")
def plugin():
    return Audible()


def test_region_switch_refreshes_candidates(plugin, tmp_path, monkeypatch):
    item = Item(path=bytes(tmp_path / "book.m4b"), album="A Book", region="us")
    task = ImportTask(None, [item.path], [item])
    task.candidates = ["old result"]
    lookup = Mock(return_value=(["new result"], None))
    monkeypatch.setattr("beets.importer.tasks.tag_album", lookup)
    monkeypatch.setattr("beetsplug.audible.ui.input_", lambda prompt: "uk")

    plugin.book_level_region_switch(None, task)

    lookup.assert_called_once_with(task.source, search_ids=[])
    assert task.source.items[0]["region"] == "uk"
    assert task.candidates == ["new result"]


@pytest.mark.parametrize(
    ("album", "title"),
    [
        (None, "Other Book"),
        ("", "Other Book"),
        ("(Unabridged)", "Other Book"),
        ("...", "Other Book"),
        ("A Book", "  "),
        ("A Book", None),
    ],
)
def test_empty_titles_preserve_candidate_chapters(plugin, tmp_path, monkeypatch, album, title):
    item = Item(path=bytes(tmp_path / "book.m4b"), title="Local file")
    chapters = [TrackInfo(title="One", index=1, length=30), TrackInfo(title="Two", index=2, length=45)]
    candidate = AlbumInfo(album=title, tracks=chapters, is_chapter_data_accurate=True)
    monkeypatch.setattr(plugin, "get_albums", lambda query, region: [candidate])

    results = plugin.candidates([item], "Author", album, False)

    assert results[0].tracks == chapters


def test_matching_title_still_aligns_chapters(plugin, tmp_path, monkeypatch):
    item = Item(path=bytes(tmp_path / "book.m4b"), title="Local file")
    chapters = [TrackInfo(title="One", index=1, length=30), TrackInfo(title="Two", index=2, length=45)]
    candidate = AlbumInfo(album="A Book: A Story", tracks=chapters, is_chapter_data_accurate=True)
    monkeypatch.setattr(plugin, "get_albums", lambda query, region: [candidate])

    results = plugin.candidates([item], "Author", "A Book (Unabridged)", False)

    assert [track.title for track in results[0].tracks] == ["Local file"]
