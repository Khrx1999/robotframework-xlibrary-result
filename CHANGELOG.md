# Changelog

All notable changes to **robotframework-xlibrary-result** will be documented
in this file. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.0.1] — 2026-05-08

### Fixed (correctness — comparison engine)
- **`ignore_paths`** in ``Compare Dict to Dict`` / ``Compare List of Dict to
  List of Dict`` now matches on path-segment boundaries. The previous
  ``startswith`` check silently dropped sibling fields that merely shared a
  prefix (e.g. ``ignore_paths=['name']`` also skipped ``name2``,
  ``nameSuffix``, ``name_first``). Could produce false PASS results.
- **`ignore_case`** is now correctly forwarded through every recursion path
  (``_compare_dicts`` ↔ ``_compare_lists`` ↔ ``_compare_values``) and through
  the parallel-search thread pool. Previously the flag was accepted at the
  keyword level but silently dropped when the comparison recursed into a
  nested dict — case-folded fields appeared to mismatch.
- **`ignore_indexes`** is now honoured when the two lists differ in length.
  Previously a length mismatch short-circuited with a whole-list diff, even
  if every "extra" index was already in ``ignore_indexes``.

### Fixed (correctness — HTML report writer)
- ``Write Steps To HTML`` no longer crashes with ``TypeError: argument of type
  'NoneType' is not iterable`` when called with ``test_data=None``. The keyword
  signature has always allowed ``None``; the per-test-case writer now guards.
- Per-test-case HTML files (``*_TC_001.html`` …) are now written atomically
  (write-to-tmp + ``os.replace``) and the writer raises ``ReportGenerationError``
  on retry exhaustion. Previously a failed write left a partial file on disk
  and the suite teardown reported success.

### Fixed (correctness — Robot variable lookup)
- ``ImageProcessor._get_base_directory`` looks up ``${OUTPUT DIR}`` (with the
  space — the actual Robot variable name) instead of the non-existent
  ``${OUTPUT_DIR}``. The wrong name silently dropped to ``cwd`` and wrote
  comparison images in the project root for users who used ``ImageProcessor``
  standalone (not via ``XLibraryResult``).

### Fixed (release packaging)
- Re-publish 1.0.0 wheel content. The 1.0.0 release on PyPI shipped an outdated
  build that was missing the ``Load Report Config`` keyword and the
  ``load_report_config`` Python helper; both are now correctly bundled.
- Pyright suppression comments added to all Robot Framework imports
  (``robot.api.deco``, ``robot.libraries.BuiltIn``, ``robot.version``,
  ``robot.api.logger``) so the package type-checks cleanly under
  basedpyright strict mode in editor environments where the
  ``robotframework`` install is not visible to the analyzer.

### Changed
- Package renamed from the typo ``robotframwork-xlibrary-result`` (missing ``e``)
  to the correctly-spelled ``robotframework-xlibrary-result``. Import path is
  now ``import robotframework_xlibrary_result``.
- Rewrote ``README.md`` for clarity — added Table of Contents, grouped
  the full keyword reference (18 keywords) into Setup / Logging / API /
  Comparison / Validation, and trimmed maintainer-only sections.
- Added ``INSTALL.md`` with extended installation instructions.
- Bumped Pillow lower bound from ``9.0`` to ``9.4`` to match annotation API.

### Added
- ``scripts/release.sh`` — automated release pipeline (twine check →
  TestPyPI → PyPI → GitHub Release) with safe token handling.

## [1.0.0] — 2026-05-07

First public release on PyPI. Extracted from the **Automate V3** internal
framework into a standalone, pip-installable Robot Framework library
under the **MIT licence**.

### Added
- ``XLibraryResult`` Robot Framework keyword class — drop-in HTML report engine.
- Bundled default ``report.yaml`` (``defaults/report.yaml``) — works out-of-the-box
  with **zero project configuration**; project-level ``CONFIG/REPORT_CONFIG/report.yaml``
  is automatically picked up if present.
- ``DEFAULT_CONFIG`` Python dict re-exported at top level.
- API request/response logger with cURL preview, sensitive header masking,
  HTTP status badge, and side-by-side request/response tabs.
- Deep-diff data comparator (dict↔dict, list↔list, dict-in-list) with
  3-mode viewer (Table / JSON / Inline).
- JSON Schema validator (Draft 7) with rich tree-style error rendering;
  optional ``CustomSchemaValidator`` integration when installed externally.
- Image processor: pixel / histogram / template / ORB algorithms with
  side-by-side preview and similarity bar in the report.
- Screenshot annotator: caption overlay + step badge ("N/total") with
  status icons, fully driven by ``report.yaml``.
- Type hints throughout — ``py.typed`` marker included so downstream users
  benefit from MyPy / Pyright inference.
- Public exception hierarchy (``XLibraryResultError`` and 11 domain
  subclasses) re-exported from the package root.

### Changed (vs. internal Automate V3 source)
- Switched all internal imports from absolute ``from modules.X``,
  ``from utils.X``, ``from filters import …`` to **explicit relative imports**
  (``from .modules.X``, ``from ..utils.X`` …) so the package works in any
  install layout.
- Vendored ``report_config_loader.py`` and ``config_loader.py`` from the
  V3 ``LIBRARY_CUSTOM/COMMON/`` directory; pip users no longer need that
  external dependency.
- Removed two ``sys.path.insert`` hacks in ``step_logger.py`` that walked
  up to ``../../COMMON`` and ``modules/`` — relative imports replace both.
- Generic-ised the bundled ``report.yaml`` defaults (no organisation-specific
  branding); ``DEFAULT_CONFIG`` now points to ``"Your Project"`` etc.

### Removed
- Hardcoded ``automation.libraries.poc.CustomSchemaValidator`` import in
  ``schema_validator.py`` — kept only the public ``CustomSchemaValidator``
  fallback path. ``jsonschema.Draft7Validator`` remains the default.
- Personal author attribution lines from public-facing docstrings
  (kept in ``LICENSE`` and ``pyproject.toml`` ``authors`` field).

[Unreleased]: https://github.com/Khrx1999/robotframework-xlibrary-result/compare/v1.0.1...HEAD
[1.0.1]:      https://github.com/Khrx1999/robotframework-xlibrary-result/releases/tag/v1.0.1
[1.0.0]:      https://github.com/Khrx1999/robotframework-xlibrary-result/releases/tag/v1.0.0
