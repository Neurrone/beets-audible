"""End-to-end tests: run ``beet import`` on real files, faking only the network and the keyboard."""

import io
import textwrap
from urllib.error import HTTPError, URLError

import beets.plugins
import mediafile
import pytest
from beets.test.helper import PluginTestHelper

from .audio import write_audio

TAGS = {"album": "A Book", "artist": "Ann Author", "albumartist": "Ann Author"}


@pytest.mark.usefixtures("io")
class ImportHelper(PluginTestHelper):
    plugin = "audible"
    other_plugins: tuple[str, ...] = ()
    preload_plugin = False  # let each test set options before the plugin is created

    @pytest.fixture(autouse=True)
    def _source(self, setup, tmp_path):
        self.source = tmp_path / "source"

    def add_files(self, *names, folder="Folder", ext="mp3", **tags):
        """Create one file per name, using the name as its title too."""
        for track, name in enumerate(names, start=1):
            write_audio(self.source / folder / f"{name}.{ext}", title=name, track=track, **tags)
        return self.source / folder

    def run_import(self, *answers, **audible_options):
        """Import everything, answering the prompts in order. Running out of answers is an error."""
        self.config["import"]["timid"] = True  # always prompt, even for perfect matches
        self.config["audible"].set(audible_options)
        self.config["plugins"] = [self.plugin, *self.other_plugins]
        beets.plugins.load_plugins()
        for answer in answers:
            self.io.addinput(answer)
        self.run_command("import", str(self.source))

    def titles(self):
        return [item.title for item in sorted(self.lib.items(), key=lambda item: item.track)]


class TestImport(ImportHelper):
    @pytest.mark.parametrize("ext", ["mp3", "m4b"])
    def test_writes_tags_and_helper_files(self, audible, ext):
        audible.add_book(
            "B1",
            "A Book",
            subtitle="The Subtitle",
            chapters=("One", "Two"),
            seriesPrimary={"asin": "S1", "name": "A Series", "position": "2"},
        )
        self.add_files("a", "b", ext=ext, **TAGS)

        self.run_import("a")

        assert self.titles() == ["One", "Two"]
        path = self.lib.items().get().filepath
        media = mediafile.MediaFile(path)
        expected = {
            "title": "One",
            "track": 1,
            "album": "A Book",
            "subtitle": "The Subtitle",
            "artist": "Ann Author, Ned Narrator",
            "albumartist": "Ann Author",
            "composers": ["Ned Narrator"],
            "genres": ["Fantasy"],
            "grouping": "A Series, Book #2",
            "album_sort": "A Series 2 - A Book",
            "series_name": "A Series",
            "series_position": "2",
            "comments": "A **great** summary.",
            "label": "Publisher",
            "asin": "B1",
            "year": 2020,
            "month": 1,
            "day": 2,
        }
        if ext == "m4b":
            del expected["subtitle"]  # MediaFile has no M4B mapping for this
            expected |= {
                "desc": "A **great** summary.",
                "itunes_media_type": "2",
                "show_movement": "1",
                "mvi": "2",
                "album_url": "https://www.audible.com/pd/B1",
            }
        assert {name: getattr(media, name) for name in expected} == expected
        assert (path.parent / "desc.txt").read_text() == "A **great** summary."
        assert (path.parent / "reader.txt").read_text() == "Ned Narrator"
        assert (path.parent / "cover.jpg").read_bytes() == b"cover image"

    def test_helper_files_can_be_disabled(self, audible):
        audible.add_book("B1", "A Book")
        self.add_files("a", **TAGS)

        self.run_import("a", fetch_art=False, write_description_file=False, write_reader_file=False)

        folder = self.lib.items().get().filepath.parent
        assert [path.suffix for path in folder.iterdir()] == [".mp3"]

    def test_untagged_files_are_searched_by_folder_name(self, audible):
        audible.add_book("B1", "A Book", chapters=("One", "Two", "Three"))
        self.add_files("a", "b", folder="A Book")

        self.run_import("a")

        assert audible.searches == [("us", "A Book")]
        assert self.titles() == ["a", "b"]

    @pytest.mark.parametrize("suffix", ["CD1", "disc 2", "Disk 3", "(Unabridged)"])
    def test_search_leaves_out_edition_details(self, audible, suffix):
        audible.add_book("B1", "A Book")
        self.add_files("a", folder=f"A Book {suffix}")

        self.run_import("a")

        assert [keywords.strip() for _, keywords in audible.searches] == ["A Book"]

    def test_folder_name_with_braces(self, audible):
        """Audiobookshelf's folder convention puts the narrator in braces."""
        audible.add_book("B1", "A Book")
        self.add_files("a", folder="A Book {Ned Narrator}")

        self.run_import("a")

        assert [album.album for album in self.lib.albums()] == ["A Book"]

    def test_unpadded_file_names_are_numbered_naturally(self, audible):
        audible.add_book("B1", "A Book")
        names = [f"part {n}" for n in range(1, 12)]
        self.add_files(*names, **TAGS)

        self.run_import("a")

        assert self.titles() == names

    def test_downloaded_cover_is_not_left_behind(self, audible, tmp_path, monkeypatch):
        downloads = tmp_path / "downloads"
        downloads.mkdir()
        monkeypatch.setattr("tempfile.tempdir", str(downloads))
        audible.add_book("B1", "A Book")
        self.add_files("a", **TAGS)

        self.run_import("a")

        assert self.lib.albums().get().artpath
        assert [path.name for path in downloads.glob("*.jpg")] == []

    def test_non_ascii_description(self, audible):
        audible.add_book("B1", "A Book", summary="<p>Café 日本</p>")
        self.add_files("a", **TAGS)

        self.run_import("a")

        folder = self.lib.items().get().filepath.parent
        assert (folder / "desc.txt").read_text(encoding="utf-8") == "Café 日本"

    def test_as_is_import_writes_helper_files_from_tags(self, audible):
        self.add_files("a", **TAGS, comments="From tags", composers=["Tagged Narrator"])

        self.run_import("u")

        folder = self.lib.items().get().filepath.parent
        assert (folder / "desc.txt").read_text() == "From tags"
        assert (folder / "reader.txt").read_text() == "Tagged Narrator"

    def test_as_is_import_does_not_write_empty_helper_files(self, audible):
        self.add_files("a", **TAGS)

        self.run_import("u")

        folder = self.lib.items().get().filepath.parent
        assert [path.suffix for path in folder.iterdir()] == [".mp3"]

    @pytest.mark.parametrize(
        ("answer", "description"),
        [("u", "Existing"), ("a", "A **great** summary.")],
        ids=["as-is-keeps", "apply-overwrites"],
    )
    def test_existing_description_when_importing_in_place(self, audible, answer, description):
        audible.add_book("B1", "A Book")
        folder = self.add_files("a", **TAGS, comments="Ripped with X")
        (folder / "desc.txt").write_text("Existing")
        self.config["import"]["copy"] = False

        self.run_import(answer)

        assert (folder / "desc.txt").read_text() == description

    def test_goodreads_original_date(self, audible):
        audible.goodreads_date = (1937, 9, 21)
        audible.add_book("B1", "A Book")
        self.add_files("a", **TAGS)

        self.run_import("a", goodreads_apikey="key")

        item = self.lib.items().get()
        assert (item.year, item.original_year, item.original_month, item.original_day) == (2020, 1937, 9, 21)


class TestPrompts(ImportHelper):
    def test_region_switch_searches_the_new_region(self, audible):
        """Regression test for #88."""
        audible.add_book("US1", "A Book")
        audible.add_book("UK1", "A Book", region="uk")
        self.add_files("a", **TAGS)

        self.run_import("n", "uk", "a")

        assert [region for region, _ in audible.searches] == ["us", "uk"]
        assert [(item.asin, item.region) for item in self.lib.items()] == [("UK1", "uk")]

    def test_entered_asin_uses_the_switched_region(self, audible):
        audible.add_book("US1", "A Book")
        audible.add_book("UK1", "A Book", region="uk")
        audible.add_book("UK2", "Another Book", region="uk", in_search=False)
        self.add_files("a", **TAGS)

        self.run_import("n", "uk", "i", "UK2", "a")

        assert [item.asin for item in self.lib.items()] == ["UK2"]

    def test_switched_region_only_applies_to_one_book(self, audible):
        audible.add_book("US1", "A Book")
        audible.add_book("US2", "Entered", in_search=False)
        audible.add_book("UK1", "A Book", region="uk")
        self.add_files("a", folder="1", **TAGS)
        self.add_files("b", folder="2", **TAGS | {"album": "Another"})

        self.run_import("n", "uk", "a", "i", "US2", "a")

        assert sorted(item.asin for item in self.lib.items()) == ["UK1", "US2"]

    def test_entered_asin_aligns_tracks_with_files(self, audible):
        audible.add_book("B1", "Something Else", chapters=("One", "Two", "Three"), in_search=False)
        self.add_files("a", "b", **TAGS)

        self.run_import("i", "B1", "a")

        assert self.titles() == ["a", "b"]

    def test_entered_asin_respects_match_chapters(self, audible):
        """Regression test for #73."""
        audible.add_book("B1", "A Book", chapters=("One", "Two"), in_search=False)
        self.add_files("a", "b", **TAGS)

        self.run_import("i", "B1", "a", match_chapters=False)

        assert self.titles() == ["a", "b"]


class TestLatestData(ImportHelper):
    @pytest.fixture(autouse=True)
    def _outdated_book(self, _source, audible):
        self.audible = audible
        audible.add_book("B1", "A Book", publisherName="Old", latest={"publisherName": "New"})
        self.add_files("a", **TAGS)

    def imported(self):
        return [(item.asin, item.label) for item in self.lib.items()]

    def test_saved_copy_is_used_by_default(self):
        self.run_import("a")

        assert self.imported() == [("B1", "Old")]
        assert not any("update" in url for url in self.audible.requests)

    def test_option(self):
        self.run_import("a", fetch_latest_data=True)

        assert self.imported() == [("B1", "New")]

    def test_prompt_choice(self):
        self.run_import("l", "a")

        assert self.imported() == [("B1", "New")]

    def test_prompt_choice_applies_to_entered_asin(self):
        self.audible.add_book("B2", "Entered", publisherName="Old", latest={"publisherName": "New"}, in_search=False)

        self.run_import("l", "i", "B2", "a")

        assert self.imported() == [("B2", "New")]

    def test_prompt_choice_only_applies_to_one_book(self):
        self.add_files("b", folder="Folder 2", **TAGS | {"album": "Another"})
        self.config["import"]["duplicate_action"] = "keep"

        self.run_import("l", "a", "a")

        assert sorted(self.imported()) == [("B1", "New"), ("B1", "Old")]

    def test_prompt_choice_keeps_switched_region(self):
        self.audible.add_book("UK1", "A Book", region="uk", publisherName="Old", latest={"publisherName": "New"})

        self.run_import("n", "uk", "l", "a")

        assert self.imported() == [("UK1", "New")]

    def test_falls_back_to_saved_copy(self):
        """Regression test for #78."""
        self.audible.latest_data_error = URLError("Audible is unavailable")

        self.run_import("l", "a")

        assert self.imported() == [("B1", "Old")]

    @pytest.mark.parametrize("latest", [{"publisherName": None, "authors": None}, {"releaseDate": "unknown"}])
    def test_falls_back_if_latest_data_is_unusable(self, latest):
        self.audible.add_book("B2", "Entered", publisherName="Old", latest=latest, in_search=False)

        self.run_import("l", "i", "B2", "a")

        assert self.imported() == [("B2", "Old")]

    def test_prompt_choice_keeps_entered_asin(self):
        self.audible.add_book("B2", "Entered", publisherName="Old", latest={"publisherName": "New"}, in_search=False)

        self.run_import("i", "B2", "l", "a")

        assert self.imported() == [("B2", "New")]


class TestLibraryReimport(ImportHelper):
    """With ``beet import -L``, books already have an ID, which Beets looks up before showing the prompt."""

    db_on_disk = True  # IDs are looked up in another thread, which can't access an in-memory database

    def reimport(self, *answers, **audible_options):
        self.config["audible"].set(audible_options)
        for answer in answers:
            self.io.addinput(answer)
        self.run_command("import", "-L")

    def imported(self):
        return sorted((item.asin, item.region, item.label) for item in self.lib.items())

    def test_book_is_not_a_duplicate_of_itself(self, audible):
        """Beets used to offer to remove the "old" files, which were the only ones."""
        audible.add_book("B1", "A Book")
        self.add_files("a", **TAGS)
        self.run_import("a")
        [path] = [item.filepath for item in self.lib.items()]

        self.reimport("a")

        assert [item.filepath for item in self.lib.items()] == [path]
        assert path.exists()

    def test_switching_region(self, audible):
        audible.add_book("B1", "A Book", publisherName="US")
        audible.add_book("B1", "A Book", region="uk", publisherName="UK")
        self.add_files("a", **TAGS)
        self.run_import("a")

        self.reimport("n", "uk", "a")

        # Beets keeps the previous value of custom fields such as the region when re-importing, so only check the label
        assert [item.label for item in self.lib.items()] == ["UK"]

    def test_latest_data(self, audible):
        audible.add_book("B1", "A Book", publisherName="Old", latest={"publisherName": "New"})
        self.add_files("a", **TAGS)
        self.run_import("a")

        self.reimport("l", "a")

        assert self.imported() == [("B1", "us", "New")]

    def test_books_keep_their_own_region(self, audible):
        for region in ("us", "uk"):
            audible.add_book("B1", "A Book", region=region, publisherName=f"Publisher {region}")
            audible.add_book("B2", "Another", region=region, publisherName=f"Publisher {region}")
        self.add_files("a", folder="1", **TAGS)
        self.add_files("b", folder="2", **TAGS | {"album": "Another"})
        self.run_import("n", "uk", "i", "B1", "a", "i", "B2", "a")
        before = [("B1", "uk", "Publisher uk"), ("B2", "us", "Publisher us")]
        assert self.imported() == before

        # Near perfect matches are applied without a prompt, using only the lookup by ID
        self.config["import"]["timid"] = False
        self.reimport()

        assert self.imported() == before


class TestMetadata(ImportHelper):
    SERIES = {"seriesPrimary": {"name": "A Series", "position": "2"}}  # noqa: RUF012

    def import_book(self, audible, title="A Book", *, options=None, **fields):
        audible.add_book("B1", title, **fields)
        self.add_files("a", **TAGS)
        self.run_import("a", **options or {})
        return self.lib.items().get()

    @pytest.mark.parametrize(("keep", "album"), [(True, "A Book, Book 2"), (False, "A Book")])
    def test_keep_series_reference_in_title(self, audible, keep, album):
        options = {"keep_series_reference_in_title": keep}

        assert self.import_book(audible, "A Book, Book 2", options=options, **self.SERIES).album == album

    @pytest.mark.parametrize(("keep", "subtitle"), [(True, "A Series, Book 2"), (False, None)])
    def test_keep_series_reference_in_subtitle(self, audible, keep, subtitle):
        options = {"keep_series_reference_in_subtitle": keep}
        item = self.import_book(audible, subtitle="A Series, Book 2", options=options, **self.SERIES)

        assert (item.subtitle or None) == subtitle

    # 1 and 0 are used by some existing configurations
    @pytest.mark.parametrize(
        ("include", "artist"),
        [(True, "Ann Author, Ned Narrator"), (1, "Ann Author, Ned Narrator"), (False, "Ann Author"), (0, "Ann Author")],
    )
    def test_include_narrator_in_artists(self, audible, include, artist):
        assert self.import_book(audible, options={"include_narrator_in_artists": include}).artist == artist

    def test_goodreads_key_with_only_digits(self, audible):
        audible.goodreads_date = (1937, 9, 21)

        assert self.import_book(audible, options={"goodreads_apikey": 123}).original_year == 1937

    def test_missing_cover(self, audible):
        self.import_book(audible, without=["image"])

        assert self.lib.albums().get().artpath is None

    def test_unreleased_books_are_not_offered(self, audible):
        audible.add_book("B0", "A Book", releaseDate="2999-01-01T00:00:00.000Z")

        assert self.import_book(audible).asin == "B1"
        assert not any("B0" in url for url in audible.requests)

    def test_only_missing_chapters_are_ignored(self, audible):
        """Other errors may be temporary, so don't pretend that the book has no chapters."""
        audible.chapters_error = HTTPError("https://test", 500, "error", {}, io.BytesIO())
        audible.add_book("B1", "A Book")
        self.add_files("a", **TAGS)

        self.run_import("s")

        assert "No matching release found" in self.io.getoutput()

    @pytest.mark.parametrize(
        ("files", "accurate", "warns"),
        [(["a"], False, True), (["a"], True, False), (["a", "b"], False, False)],
        ids=["inaccurate", "accurate", "chapters-not-used"],
    )
    def test_warns_about_inaccurate_chapters(self, audible, caplog, files, accurate, warns):
        audible.add_book("B1", "A Book", accurate_chapters=accurate)
        self.add_files(*files, **TAGS)

        self.run_import("a")

        assert ("could be inaccurate" in caplog.text) == warns


class TestEmbedArt(ImportHelper):
    other_plugins = ("embedart",)

    @pytest.mark.parametrize("ext", ["mp3", "m4b"])
    def test_cover_is_embedded(self, audible, ext):
        """Regression test for #60."""
        audible.cover = b"\xff\xd8\xff\xe0\x00\x10JFIF"  # enough to be recognised as a JPEG
        audible.add_book("B1", "A Book")
        self.add_files("a", ext=ext, **TAGS)

        self.run_import("a")

        assert mediafile.MediaFile(self.lib.items().get().filepath).art == audible.cover


class TestIncompleteResponses(ImportHelper):
    """Audnex documents these fields as optional."""

    @pytest.mark.parametrize("field", ["genres", "image", "narrators"])
    def test_missing_field(self, audible, field):
        audible.add_book("B1", "A Book", without=[field])
        self.add_files("a", **TAGS)

        self.run_import("a")

        assert [item.asin for item in self.lib.items()] == ["B1"]

    def test_series_without_asin(self, audible):
        audible.add_book("B1", "A Book", seriesPrimary={"name": "A Series"})
        self.add_files("a", **TAGS)

        self.run_import("a")

        assert [item.series_name for item in self.lib.items()] == ["A Series"]

    def test_book_without_chapter_data(self, audible):
        audible.add_book("B1", "A Book", chapters=None)
        self.add_files("a", "b", **TAGS)

        self.run_import("a")

        assert self.titles() == ["a", "b"]

    def test_goodreads_unavailable(self, audible):
        audible.goodreads_error = URLError("down")
        audible.add_book("B1", "A Book")
        self.add_files("a", **TAGS)

        self.run_import("a", goodreads_apikey="key")

        assert [(item.asin, item.original_year) for item in self.lib.items()] == [("B1", 2020)]

    def test_one_bad_result_does_not_hide_the_others(self, audible):
        audible.add_book("B1", "A Book")
        audible.add_book("B2", "Broken", without=["title"], chapters=())
        self.add_files("a", **TAGS)

        self.run_import("a")

        assert [item.asin for item in self.lib.items()] == ["B1"]


class TestMetadataYml(ImportHelper):
    METADATA = """\
        title: A Dramatization
        authors: ["Ann Author", "Bob Author"]
        narrators: ["Ned Narrator"]
        description: Café
        genres: ["fantasy"]
        releaseDate: 2008-08-19
        publisher: BBC
        """

    def add_metadata(self, extra=""):
        text = textwrap.dedent(self.METADATA) + extra
        (self.source / "Folder" / "metadata.yml").write_text(text, encoding="utf-8")

    @pytest.mark.parametrize("ext", ["mp3", "m4b"])
    def test_import(self, audible, ext):
        self.add_files("a", "b", ext=ext, **TAGS)
        self.add_metadata('series: A Series\nseriesPosition: "1-3"\n')

        self.run_import("a")

        assert audible.requests == []
        assert self.titles() == ["a", "b"]
        path = self.lib.items().get().filepath
        media = mediafile.MediaFile(path)
        assert (media.album, media.albumartist) == ("A Dramatization", "Ann Author, Bob Author")
        assert (media.series_name, media.series_position) == ("A Series", "1-3")
        assert (media.year, media.month, media.day) == (2008, 8, 19)
        assert (path.parent / "reader.txt").read_text() == "Ned Narrator"

    @pytest.mark.parametrize("ext", ["mp3", "m4b"])
    def test_unquoted_series_position(self, audible, ext):
        self.add_files("a", ext=ext, **TAGS)
        self.add_metadata("series: A Series\nseriesPosition: 1\n")

        self.run_import("a")

        assert mediafile.MediaFile(self.lib.items().get().filepath).series_position == "1"

    @pytest.mark.parametrize("value", ['"2008-08-19"', "2008-08-19 01:02:03", "2008-08-19T00:00:00.000Z"])
    def test_release_date_formats(self, audible, value):
        self.add_files("a", **TAGS)
        self.add_metadata()
        path = self.source / "Folder" / "metadata.yml"
        path.write_text(path.read_text(encoding="utf-8").replace("2008-08-19", value), encoding="utf-8")

        self.run_import("a")

        item = self.lib.items().get()
        assert (item.year, item.month, item.day) == (2008, 8, 19)
