# Changelog

## Unreleased

### Fix

- Refresh candidates after switching a book's region during import with Beets 2.14 (#88).
- Preserve candidate chapters when either title is empty after normalization (#86).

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
