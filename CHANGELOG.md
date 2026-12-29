# Changelog

## v1.8.0 (2026-12-29)

### Breaking Changes

- Update to require Beets 2.15.0
- Require Python `>=3.11.5`, following Beets
- If Beets' `match.ignored` setting contains `missing_tracks` or `unmatched_tracks`, books whose number of files differs from the number of chapters on Audible are now always hidden. Remove these from the setting, which is empty by default

### Changes

- Use the book data saved by Audnex by default, instead of asking it to check Audible for newer data every time. This was slow and could cause errors. To get the latest data, press `L` at the import prompt for a single book, or set the new `fetch_latest_data` option. The saved copy is used if this fails. Fixes #78, thanks to @chancez for the idea

### Fix

- Fix books being treated as duplicates of themselves when re-importing them from the library with `beet import -L`. Choosing to remove the old copy could delete the audio files
- Look up each book in its own region when re-importing from the library
- Fix crash when switching a book's region during import. IDs entered at the prompt are now also looked up in that region. Fixes #88
- Fix crash when the `embedart` plugin is enabled. Fixes #60
- Number tracks correctly when file names aren't zero-padded (1, 2, 10 instead of 1, 10, 2)
- Keep the other search results when one of them can't be used, instead of discarding all of them
- Support books without chapter data, a cover image or narrators
- Fall back to the audiobook's release date if Goodreads is unavailable, instead of finding no matches
- Retry when the connection fails, wait between all attempts, and don't retry requests which the server rejects
- Fix logging errors for names containing braces, such as `Book {Narrator}`
- Delete downloaded cover art from the temporary folder after importing it
- Don't write empty `desc.txt` and `reader.txt` files, or overwrite existing ones when importing a book as-is
- Always write `desc.txt` and `reader.txt`, and read `metadata.yml`, as UTF-8
- Allow `releaseDate` in `metadata.yml` to be quoted
- Ignore "disk 1" when searching, as was already the case for "disc 1" and "CD1"

### Other

- Search faster by fetching books in parallel
- Don't access the network when Beets starts, and remove the `tldextract` dependency
- Decide how to match tracks to files in one place, without comparing titles. Closes #86
- Remove `musicbrainz.enabled` from the recommended config, as Beets has deprecated it. Leave `musicbrainz` out of `plugins` instead
- Add end-to-end tests which don't need audio files or network access

## v1.7.1 (2026-09-16)

### Fix

- Change the import prompt shortcut for switching a book's region from `R` to `N`. Beets 2.14.0 added a built-in `R` (Rescan directory) choice, which caused the plugin's choice to be dropped with a conflict warning on every import.

## v1.7.0 (2026-09-14)

### Breaking Changes

- Update to require Beets 2.14.0

### Other

- Build with `uv_build>=0.12.0,<0.13.0`, fixes #87

## v1.6.0 (2026-06-26)

### Breaking Changes

- Update to require Beets 2.12.0

## v1.5.0 (2026-06-03)

### Breaking Changes

- Update to Beets 2.11.0
- Stop registering a custom `subtitle` media field and rely on Beets 2.11's built-in subtitle field. As a result, M4B freeform subtitle tag writes are no longer added by this plugin.

## v1.4.0 (2026-03-22)

### Breaking Changes

- Require Beets `>=2.7.1,<2.8`

### Fix

- Update Confuse to v2.2.0 to match the version Beets uses. Fixes #84

## v1.3.1 (2026-02-08)

### Fix

- Require `confuse<2.2` to work around error when running in Docker, see #84
- Require `mediafile<0.14.0` to work around error when running in Docker, see #83

## v1.3.0 (2026-02-08)

### Breaking Changes

- Require Beets `>=2.6.1,<2.7`
- Require Python `>=3.10`

### Fix

- Use the newly introduced `album_matched` event to align tracks for manual ASIN matches instead of relying on import-task state
- Update use of deprecated Beets APIs (`PromptChoice` import path and logger warnings)

## v1.2.1 (2025-11-16)

### Fix

- Syntax error which broke the plugin when importing audiobooks

## v1.2.0 (2025-11-16)

### Fix

- Entering an asin manually dring import now runs the chapter detection logic, preventing chapter mismatches from appearing

### Internal

- Switch to using the uv build backend
- Use Ruff for formatting and linting

## v1.1.0 (2025-10-14)

### Breaking Changes

- Bump Beets version requirement to v2.5.x instead of 2.x, since Beets makes breaking changes even for minor releases
- Bump minimum Python requirement to 3.9 to match Beets

### Fix

- Account for breaking changes in Beets 2.5.0

## v1.0.2 (2025-05-19)

### Fix

- Disable reading and writing of the `WOAF` tag for MP3 files to work around an [upstream bug in Beets](https://github.com/Neurrone/beets-audible/issues/71)

### Dependencies

- Bumped markdownify from 0.14 to be compatible with v1.x

## v1.0.1 (2024-12-19)

### Fix

- Loosen version constraints so that things like non-major Beets updates won't conflict with Beet-audible's dependency requirements

## v1.0.0 (2024-11-03)

### Breaking Changes

- Bump Beets version requirement to v2.0.0
- Bump minimum support Python version to 3.8

### Feature

- Add ability to remove series-related info from title and subtitle
- Add support for other Audible regions besides the US, which is the default

### Fix

- When rate-limited by Audible, use `retry-after` response header to wait the appropriate amount of time before retrying

## v0.1.0 (2022-11-27)

- Initial release
