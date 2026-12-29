import pytest
from beets.autotag import AlbumMatch
from beets.autotag.distance import Distance
from beets.autotag.hooks import AlbumInfo, TrackInfo
from beets.library import Item

from beetsplug.audible import Audible

NATURAL_SORT_BUG = pytest.mark.xfail(strict=True, reason="natsort does not sort bytes naturally")


@pytest.fixture
def plugin():
    return Audible()


@pytest.mark.parametrize(
    ("chapters", "files", "match_chapters", "expected"),
    [
        pytest.param(["A", "B"], ["1", "2"], True, ["A", "B"], id="same-count-keeps-chapters"),
        pytest.param(["A", "B"], ["1", "2"], False, ["1", "2"], id="match-chapters-off"),
        pytest.param(["A", "B", "C"], ["1", "2"], True, ["1", "2"], id="fewer-files"),
        pytest.param(["A"], ["2", "1"], True, ["1", "2"], id="unsorted-files"),
        pytest.param(["A"], ["ch 10", "ch 2"], True, ["ch 2", "ch 10"], id="natural-order", marks=NATURAL_SORT_BUG),
        pytest.param(
            ["A"],
            ["CD10/1", "CD2/10", "CD2/9"],
            True,
            ["CD2/9", "CD2/10", "CD10/1"],
            id="multiple-discs",
            marks=NATURAL_SORT_BUG,
        ),
    ],
)
def test_track_titles(plugin, chapters, files, match_chapters, expected):
    plugin.config["match_chapters"] = match_chapters
    tracks = [TrackInfo(title=title, index=i, length=1) for i, title in enumerate(chapters, start=1)]
    album = AlbumInfo(tracks=tracks, album="A Book")
    items = [Item(path=f"/in/{name}.mp3".encode(), title=name, length=10) for name in files]

    plugin.maybe_align_tracks_with_items(album, items)

    assert [track.title for track in album.tracks] == expected
    assert [track.index for track in album.tracks] == list(range(1, len(expected) + 1))


@pytest.mark.parametrize(("data_source", "expected"), [("Audible", ["1", "2"]), ("YAML", ["A"])])
def test_only_audible_matches_are_realigned(plugin, data_source, expected):
    album = AlbumInfo(tracks=[TrackInfo(title="A", index=1, length=1)], album="A Book", data_source=data_source)
    items = [Item(path=f"/in/{name}.mp3".encode(), title=name, length=10) for name in ("1", "2")]
    match = AlbumMatch(Distance(), album, mapping={items[0]: album.tracks[0]}, extra_items=[items[1]])

    plugin.on_album_matched(match)

    assert [track.title for track in match.info.tracks] == expected
    assert [track.title for track in match.mapping.values()] == expected
