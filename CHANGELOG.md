# Changelog

All notable changes to **robotframework-xlibrary-result** will be documented
in this file. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed
- Package renamed from the typo ``robotframwork-xlibrary-result`` (missing ``e``)
  to the correctly-spelled ``robotframework-xlibrary-result``. Import path is
  now ``import robotframework_xlibrary_result``.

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

[Unreleased]: https://github.com/Khrx1999/robotframework-xlibrary-result/compare/v1.0.0...HEAD
[1.0.0]:      https://github.com/Khrx1999/robotframework-xlibrary-result/releases/tag/v1.0.0
