import datetime
import os
import pathlib
import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from tempfile import NamedTemporaryFile

import mediafile
import yaml
from beets import importer, logging, ui, util
from beets.autotag.distance import distance
from beets.autotag.hooks import AlbumInfo, TrackInfo
from beets.autotag.match import assign_items
from beets.metadata_plugins import MetadataSourcePlugin
from beets.util import PromptChoice, get_most_common_tags
from beets.util.color import colorize
from natsort import os_sorted

from .album_info import build_album_info, strip_series_from_subtitle, strip_series_from_title
from .api import (
    AUDIBLE_REGIONS,
    get_audible_album_region,
    get_book_info,
    make_request,
    search_audible,
)
from .book import Book, Chapter
from .goodreads import get_original_date

# Books to fetch at the same time when searching
MAX_PARALLEL_BOOKS = 5


class Audible(MetadataSourcePlugin):
    data_source = "Audible"

    def __init__(self):
        super().__init__()

        self.config.add(
            {
                "fetch_art": True,
                "match_chapters": True,
                "data_source_mismatch_penalty": 0.0,
                "write_description_file": True,
                "write_reader_file": True,
                "include_narrator_in_artists": True,
                "keep_series_reference_in_title": True,
                "keep_series_reference_in_subtitle": True,
                "goodreads_apikey": None,
                "region": "us",
                "fetch_latest_data": False,
            }
        )
        self.config["goodreads_apikey"].redact = True
        # Check that a 'region' value in the config is one of the provided choices
        self.config["region"].as_choice(AUDIBLE_REGIONS)
        # Mapping of asin to cover art urls
        self.cover_art_urls = {}
        # stores paths of downloaded cover art to be used during import
        self.cover_art = {}
        # album_for_id() isn't told which book an ID is for, but needs to know its region. These are the first item of
        # the book being prompted for, and of each book which already had an ID, such as when re-importing the library.
        # Lookups run in another thread than prompts, so a book's own ID must not depend on the current prompt.
        self.prompt_item = None
        self.item_by_id = {}
        # First file of each book for which the latest data was requested at the prompt
        self.fetch_latest_for = set()

        self.register_listener("write", self.on_write)
        self.register_listener("import_task_files", self.on_import_task_files)
        self.register_listener("album_matched", self.on_album_matched)
        self.register_listener("import_task_start", self.on_import_task_start)
        self.register_listener("before_choose_candidate", self.before_choose_candidate_event)

        if self.config["fetch_art"]:
            self.import_stages = [self.fetch_art]

        # see the following:
        # Beet's internal mapping to tags: https://github.com/beetbox/mediafile/blob/master/mediafile.py
        # Mp3tag's mapping: https://docs.mp3tag.de/mapping/
        # Tag Mapping from the Hydrogenaudio Knowledgebase: https://wiki.hydrogenaud.io/index.php?title=Tag_Mapping
        # List of M4b tags: https://mutagen.readthedocs.io/en/latest/api/mp4.html
        album_sort = mediafile.MediaField(
            mediafile.MP3StorageStyle("TSOA"),
            mediafile.MP4StorageStyle("soal"),
            mediafile.StorageStyle("TSOA"),
            mediafile.ASFStorageStyle("WM/AlbumSortOrder"),
        )
        self.add_media_field("album_sort", album_sort)
        desc = mediafile.MediaField(mediafile.MP4StorageStyle("desc"))
        self.add_media_field("desc", desc)
        itunes_media_type = mediafile.MediaField(
            mediafile.MP4StorageStyle("stik", as_type=int),
        )
        self.add_media_field("itunes_media_type", itunes_media_type)
        show_movement = mediafile.MediaField(
            mediafile.MP4StorageStyle("shwm", as_type=int),
        )
        self.add_media_field("show_movement", show_movement)

        series_name = mediafile.MediaField(
            mediafile.MP3StorageStyle("MVNM"),
            mediafile.MP3DescStorageStyle("SERIES"),
            mediafile.MP4StorageStyle("\xa9mvn"),
            mediafile.MP4StorageStyle("----:com.apple.iTunes:SERIES"),
            mediafile.StorageStyle("MVNM"),
        )
        self.add_media_field("series_name", series_name)
        series_position = mediafile.MediaField(
            mediafile.MP3StorageStyle("MVIN"),
            mediafile.MP3DescStorageStyle("SERIES-PART"),
            # Using the "mvi" tag for M4b wouldn't work when the value can't be converted to an integer
            # For instance, an m4b containing multiple books has series position "1-3"
            # Trying to do so would cause an exception, hence why this is commented out here
            # and handled below separately
            # mediafile.MP4StorageStyle('\xa9mvi'),
            mediafile.MP4StorageStyle("----:com.apple.iTunes:SERIES-PART"),
            mediafile.StorageStyle("MVIN"),
        )
        self.add_media_field("series_position", series_position)
        mvi = mediafile.MediaField(
            mediafile.MP4StorageStyle("\xa9mvi", as_type=int),
        )
        self.add_media_field("mvi", mvi)

        album_url = mediafile.MediaField(
            # disable reading / writing of WOAF for mp3, see https://github.com/Neurrone/beets-audible/issues/71
            # mediafile.MP3StorageStyle("WOAF"),
            mediafile.MP4StorageStyle("----:com.apple.iTunes:WWWAUDIOFILE"),
            mediafile.StorageStyle("WOAF"),
            mediafile.ASFStorageStyle("WM/AudioFileURL"),
        )
        self.add_media_field("album_url", album_url)

        region = mediafile.MediaField()
        self.add_media_field("region", region)

    def candidates(self, items, artist, album, va_likely) -> list[AlbumInfo]:
        """Returns a list of AlbumInfo objects for Audible search results
        matching an album and artist (if not various).
        """
        folder_path = pathlib.Path(os.fsdecode(items[0].path)).parent
        yml_metadata_file_path = folder_path / "metadata.yml"
        if yml_metadata_file_path.is_file():
            self._log.debug("Reading data from metadata.yml")
            try:
                with open(yml_metadata_file_path, encoding="utf-8") as f:
                    data = yaml.load(f, Loader=yaml.SafeLoader)
                    return [self.get_album_from_yaml_metadata(data, items)]
            except Exception:
                self._log.error("Error while reading data from metadata.yml", exc_info=True)
                return []

        if not album and not artist:
            folder_name = folder_path.name
            self._log.warning(
                "Files missing album and artist tags. Attempting query based on folder name {}", folder_name
            )
            query = folder_name
        else:
            query = album if va_likely else f"{album} {artist}"

        # Strip medium information from query, Things like "CD1" and "disk 1"
        # can also negate an otherwise positive result.
        query = re.sub(r"(?i)\b(CD|dis[ck])\s*\d+", "", query)
        # Strip "(unabridged)" or "(abridged)"
        query = re.sub(r"(?i)\((unabridged|abridged)\)", "", query)

        region = self.get_region(items[0])
        self._log.debug("Searching Audible for {} in the '{}' region", query, region)
        albums = self.get_albums(query, region, fetch_latest=self.should_fetch_latest(items[0]))
        # on_album_matched() would do this too, but only after Beets has compared all chapters with all files, which is
        # slow, and after it has applied the match.ignored setting
        for album_info in albums:
            self.maybe_align_tracks_with_items(album_info, items)
        return albums

    def maybe_align_tracks_with_items(self, album_info, items) -> bool:
        """Replace the chapters from Audible with the files being imported, unless there is one file per chapter.

        Matching doesn't work well if the number of files and chapters differ. This white lie works extraordinarily
        well. Returns whether the tracks were replaced.
        """
        if not items or not album_info.tracks:
            return False

        if self.config["match_chapters"] and len(album_info.tracks) == len(items):
            return False

        common = {k: v for k, v in album_info.tracks[0].items() if k not in ("index", "length", "title")}
        album_info.tracks = [
            TrackInfo(**common, title=item.title, length=item.length, index=index)
            for index, item in enumerate(sort_items(items), start=1)
        ]
        album_info.is_chapter_data_accurate = None  # these aren't chapters anymore
        return True

    def get_album_from_yaml_metadata(self, data, items) -> AlbumInfo:
        """Returns an `AlbumInfo` object by populating it with details from metadata.yml"""
        # There is no chapter data, so describe the files being imported
        tracks = [Chapter(item.title, item.length) for item in sort_items(items)]
        return build_album_info(
            Book.from_yaml(data),
            tracks,
            data_source="YAML",
            include_narrator_in_artists=bool(self.config["include_narrator_in_artists"]),
        )

    def album_for_id(self, album_id) -> AlbumInfo | None:
        """
        Fetches book info by its asin and returns an AlbumInfo object
        or None if the book was not found.
        """
        asin = album_id
        self._log.debug("Searching for book {}", asin)
        try:
            item = self.item_by_id.get(asin, self.prompt_item)
            return self.get_album_info(asin, self.get_region(item), fetch_latest=self.should_fetch_latest(item))
        except Exception:
            # TODO: handle errors properly and distinguish between general errors and 404s
            self._log.debug("Exception while getting book {}", asin, exc_info=True)
            return None

    def albums_for_ids(self, ids) -> list[AlbumInfo | None]:
        with ThreadPoolExecutor(MAX_PARALLEL_BOOKS) as executor:
            return list(executor.map(self.album_for_id, ids))

    def get_albums(self, query, region, *, fetch_latest=False) -> list[AlbumInfo]:
        """Returns a list of AlbumInfo objects for an Audible search query."""

        try:
            results = search_audible(query, region)
        except Exception:
            self._log.warning("Could not connect to Audible API while searching for {0!r}", query, exc_info=True)
            return []

        today = datetime.date.today().isoformat()
        products = results.get("products", [])
        # Products without a release date are excluded too
        asins = [p["asin"] for p in products if p.get("release_date") and p["release_date"] <= today]
        if len(asins) < len(products):
            # see https://github.com/laxamentumtech/audnexus/issues/239
            self._log.info(
                "Excluded {} books which have not been released from consideration.", len(products) - len(asins)
            )

        albums = []
        with ThreadPoolExecutor(MAX_PARALLEL_BOOKS) as executor:
            futures = [executor.submit(self.get_album_info, asin, region, fetch_latest=fetch_latest) for asin in asins]
            for asin, future in zip(asins, futures, strict=True):
                try:
                    albums.append(future.result())
                except Exception as e:
                    self._log.warning("Skipping {}, as its information could not be fetched: {!r}", asin, e)
                    self._log.debug("Exception while getting book {}", asin, exc_info=True)
        return albums

    def get_album_info(self, asin, region, *, fetch_latest=False) -> AlbumInfo:
        """Returns an AlbumInfo object for a book given its asin."""

        book, chapters = get_book_info(asin, region, fetch_latest=fetch_latest)
        if not self.config["keep_series_reference_in_title"]:
            book = strip_series_from_title(book)
        if not self.config["keep_series_reference_in_subtitle"]:
            book = strip_series_from_subtitle(book)

        self.cover_art_urls[asin] = book.cover_url

        original_date = None
        if self.config["goodreads_apikey"]:
            api_key = str(self.config["goodreads_apikey"].get())
            try:
                original_date = get_original_date(api_key, self._log, asin, ", ".join(book.authors), book.title)
            except Exception as e:
                self._log.warning("Could not get the original date of {} from Goodreads: {!r}", book.title, e)

        return build_album_info(
            book,
            # Beets ignores albums without tracks
            chapters.chapters or [Chapter(book.title, book.length)],
            data_source=self.data_source,
            include_narrator_in_artists=bool(self.config["include_narrator_in_artists"]),
            original_date=original_date,
            is_chapter_data_accurate=chapters.is_accurate,
        )

    def track_for_id(self, track_id: str) -> None:
        self._log.debug("Searching for track {}", track_id)
        return None

    def item_candidates(self, item, artist, title) -> list[TrackInfo]:
        """Returns a list of TrackInfo objects for individual track search.

        Audiobooks are not searched by individual tracks, so this returns an empty list.
        """
        self._log.warning(
            "item_candidates returning empty list since searching for specific tracks in audiobooks doesn't make sense"
        )
        return []

    @staticmethod
    def on_write(item, path, tags) -> None:
        # Strip unwanted tags that Beets automatically adds
        tags["mb_albumid"] = None
        tags["mb_trackid"] = None
        tags["lyrics"] = None
        tags["bpm"] = None
        if path.endswith(b"m4b"):
            # audiobook media type, see https://exiftool.org/TagNames/QuickTime.html
            tags["desc"] = tags.get("comments")
            tags["itunes_media_type"] = 2
            if tags.get("series_name"):
                tags["show_movement"] = 1
            with suppress(Exception):
                # The "mvi" tag for m4b files only accepts integers
                tags["mvi"] = int(tags.get("series_position"))

    def fetch_art(self, session, task) -> None:
        # Only fetch art for albums
        if task.is_album:
            if task.album.artpath and os.path.isfile(task.album.artpath):
                # Album already has art (probably a re-import); skip it.
                return

            if task.choice_flag not in (importer.Action.APPLY, importer.Action.RETAG):
                return

            cover_url = self.cover_art_urls.get(task.album.asin)
            author = task.album.albumartist
            title = task.album.album
            if not cover_url:
                self._log.debug("No cover art found for {} by {}.", title, author)
                return

            try:
                cover_path = self.fetch_image(cover_url)
                self.cover_art[task] = cover_path
            except Exception:
                self._log.warning(
                    "Error while downloading cover art for {} by {} from {}", title, author, cover_url, exc_info=True
                )

    def fetch_image(self, url) -> bytes:
        """Downloads an image from a URL and returns a path to the downloaded image."""
        image = make_request(url)
        ext = url[-4:]  # e.g, ".jpg"
        with NamedTemporaryFile(suffix=ext, delete=False) as fh:
            fh.write(image)
        self._log.debug("downloaded art to: {0}", util.displayable_path(fh.name))
        return util.bytestring_path(fh.name)

    def on_import_task_files(self, task, session) -> None:
        if task.is_album:
            # The tags of books imported as-is may be of poor quality, so don't let them replace anything
            overwrite = task.choice_flag is not importer.Action.ASIS
            self.write_book_description_and_narrator(task.imported_items(), overwrite=overwrite)
        if self.config["fetch_art"] and task in self.cover_art:
            cover_path = self.cover_art.pop(task)
            try:
                # Setting the cover may make other plugins write tags, which calls on_write(). Beets asserts that a
                # plugin's log level is unset when calling it, but has set it for the listener we're in.
                self._log.setLevel(logging.NOTSET)
                # Copy instead of moving, since temporary files are only readable by their owner
                task.album.set_art(cover_path, copy=True)
                task.album.store()
            finally:
                util.remove(cover_path)

    def write_book_description_and_narrator(self, items, *, overwrite) -> None:
        """Write desc.txt and reader.txt next to the imported files, if there is something to put in them."""
        if not items:
            return

        item = items[0]
        contents = {}
        if self.config["write_description_file"]:
            contents["desc.txt"] = item.comments
        if self.config["write_reader_file"]:
            contents["reader.txt"] = ", ".join(item.composers or [])

        for name, content in contents.items():
            path = item.filepath.parent / name
            if content and (overwrite or not path.exists()):
                path.write_text(content, encoding="utf-8")

    def on_album_matched(self, match) -> None:
        """Align the tracks of each candidate with the files being imported. Beets calls this for every candidate."""
        if match.info.data_source != self.data_source:
            return

        # AlbumMatch carries matched and unmatched items separately; use both so
        # manual ASIN matches can align against the full import task.
        all_items = match.items + match.extra_items
        if not self.maybe_align_tracks_with_items(match.info, all_items):
            uses_chapters = self.config["match_chapters"] and len(match.info.tracks) == len(all_items)
            if uses_chapters and match.info.get("is_chapter_data_accurate") is False:
                self._log.warning("Chapter data for {} could be inaccurate.", match.info.album)
            return

        item_info_pairs, extra_items, extra_tracks = assign_items(all_items, match.info.tracks)
        match.mapping = dict(item_info_pairs)
        match.extra_items = extra_items
        match.extra_tracks = extra_tracks
        match.distance = distance(get_most_common_tags(all_items), match.info, item_info_pairs, len(extra_items))

    def before_choose_candidate_event(self, session, task) -> list[PromptChoice]:
        self.prompt_item = task.items[0]
        choices = [PromptChoice("n", "regioN switch", self.book_level_region_switch)]
        if not self.should_fetch_latest(self.prompt_item):
            choices.append(PromptChoice("l", "fetch Latest data", self.fetch_latest_data))
        return choices

    def on_import_task_start(self, session, task) -> None:
        for item in task.items:
            # Beets makes the paths of library items absolute when they are first read, but can't do so in the threads
            # which look up metadata. The path would stay relative, and Beets would then treat the book as a duplicate
            # of itself and may delete its files. So make sure to read them here first.
            _ = item.path
            if item.mb_albumid:
                self.item_by_id[item.mb_albumid] = task.items[0]

    def get_region(self, item) -> str:
        """Get the region of a book from its first item. This has a higher priority than the configured region."""
        return (item and get_item_region(item)) or self.config["region"].get()

    def should_fetch_latest(self, item) -> bool:
        requested = item is not None and item.path in self.fetch_latest_for
        return requested or bool(self.config["fetch_latest_data"])

    def fetch_latest_data(self, session, task) -> None:
        """Get the candidates again, asking Audnex to check Audible for newer data."""
        self.fetch_latest_for.add(task.items[0].path)
        # Look up the same books instead of searching again, since they may come from an ID which the user entered
        asins = [c.info.album_id for c in task.candidates if c.info.data_source == self.data_source]
        task.lookup_candidates(search_ids=asins)

    def book_level_region_switch(self, session, task) -> None:
        """Prompts the book level region value"""
        available_region_codes = ", ".join(colorize("text_diff_added", reg) for reg in AUDIBLE_REGIONS)

        # config level region code
        current_config_region_code = self.config["region"].get()

        # book level region code
        book_region_code = get_item_region(task.items[0])
        if book_region_code is None:
            current_book_region_code = "--"
            ui_current_config_region_code = colorize("text_highlight_minor", current_config_region_code)
            ui_current_book_region_code = colorize("text_highlight_minor", current_book_region_code)
        else:
            current_book_region_code = book_region_code
            ui_current_config_region_code = colorize("text_faint", current_config_region_code)
            ui_current_book_region_code = colorize("text_highlight_minor", current_book_region_code)

        message = (
            f"Enter region code "
            f"({available_region_codes}) "
            f"[{ui_current_config_region_code}]"
            f"[{ui_current_book_region_code}]: "
        )

        color_name = "text_highlight_minor"
        region_code = ui.input_(message)

        if region_code in AUDIBLE_REGIONS:
            task.items[0]["region"] = region_code
            if current_book_region_code != region_code:
                color_name = "changed"
                current_book_region_code = region_code

        ui.print_("Current book region code:", colorize(color_name, current_book_region_code))

        task.lookup_candidates(search_ids=[])


def sort_items(items) -> list:
    """Sort items by path, ignoring their existing track numbers. This also works for books with multiple discs."""
    return os_sorted(items, key=lambda i: os.fsdecode(i.path))


def get_item_region(item) -> str | None:
    """Get the value of the 'region' field, if it is available, or can be extracted from 'album_url'."""
    available_field_names = item.keys()
    album_url = None
    region = None

    if "album_url" in available_field_names:
        album_url = item["album_url"]

    if "region" in available_field_names:
        region = item["region"]

    # The current value of the 'region' field takes precedence over the value extracted from the 'album_url' field.
    if (region is not None) and (region in AUDIBLE_REGIONS):
        result = region
    elif album_url is not None:
        result = get_audible_album_region(album_url)
    else:
        result = None
    return result
