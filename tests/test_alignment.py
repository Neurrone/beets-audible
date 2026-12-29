import pytest
from beets.autotag import AlbumMatch
from beets.autotag.distance import Distance
from beets.autotag.hooks import AlbumInfo, TrackInfo
from beets.library import Item

from beetsplug.audible import Audible


@pytest.fixture
def plugin():
    return Audible()


def align(plugin, *, chapters, files):
    """Align a book's chapters with files, and return the resulting track titles. Files are titled after their name."""
    tracks = [TrackInfo(title=title, index=i, length=1) for i, title in enumerate(chapters, start=1)]
    album = AlbumInfo(tracks=tracks, album="A Book")
    items = [Item(path=f"/in/{name}.mp3".encode(), title=name, length=10) for name in files]

    plugin.maybe_align_tracks_with_items(album, items)

    assert [track.index for track in album.tracks] == list(range(1, len(album.tracks) + 1))
    return [track.title for track in album.tracks]


def test_keeps_chapters_if_there_is_one_file_for_each(plugin):
    titles = align(plugin, chapters=["Prologue", "Epilogue"], files=["file 1", "file 2"])

    assert titles == ["Prologue", "Epilogue"]


def test_uses_files_if_match_chapters_is_off(plugin):
    plugin.config["match_chapters"] = False

    titles = align(plugin, chapters=["Prologue", "Epilogue"], files=["file 1", "file 2"])

    assert titles == ["file 1", "file 2"]


def test_uses_files_if_their_number_differs_from_the_chapters(plugin):
    titles = align(plugin, chapters=["Prologue", "Middle", "Epilogue"], files=["file 1", "file 2"])

    assert titles == ["file 1", "file 2"]


def test_sorts_files_naturally(plugin):
    titles = align(plugin, chapters=["Prologue"], files=["file 10", "file 2", "file 1"])

    assert titles == ["file 1", "file 2", "file 10"]


def test_sorts_files_by_disc_first(plugin):
    titles = align(plugin, chapters=["Prologue"], files=["CD10/1", "CD2/10", "CD2/9"])

    assert titles == ["CD2/9", "CD2/10", "CD10/1"]


@pytest.mark.parametrize("data_source", ["Audible", "YAML"])
def test_only_audible_matches_are_aligned(plugin, data_source):
    chapter = TrackInfo(title="Prologue", index=1, length=1)
    album = AlbumInfo(tracks=[chapter], album="A Book", data_source=data_source)
    items = [Item(path=f"/in/{name}.mp3".encode(), title=name, length=10) for name in ("file 1", "file 2")]
    distance = Distance()
    distance.add("tracks", 1.0)
    match = AlbumMatch(distance, album, mapping={items[0]: chapter}, extra_items=[items[1]])

    plugin.on_album_matched(match)

    expected = ["file 1", "file 2"] if data_source == "Audible" else ["Prologue"]
    assert [track.title for track in match.info.tracks] == expected
    assert [track.title for track in match.mapping.values()] == expected
    # The files match themselves perfectly, so the distance must have been calculated again
    assert (match.distance["tracks"] > 0) == (data_source == "YAML")
