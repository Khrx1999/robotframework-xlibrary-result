# -*- coding: utf-8 -*-
"""
robotframework-xlibrary-result
=============================

HTML report generator for Robot Framework — produces rich, self-contained
HTML test reports with API request/response logging, deep-diff comparisons,
JSON Schema validation, image comparison, and screenshot annotation.

Public API
----------

>>> from robotframework_xlibrary_result import XLibraryResult

In Robot Framework::

    *** Settings ***
    Library    robotframework_xlibrary_result.XLibraryResult

The class also re-exports the most useful exceptions and helpers so that
custom keywords / Python utilities don't need to dig into submodules.
"""
from __future__ import annotations

# Public version — keep in sync with pyproject.toml [project.version]
__version__: str = "1.0.0"

# ─── Main library entry point (Robot Framework keyword class) ───────────────
from .XLibraryResult import XLibraryResult

# ─── Exception types — re-exported for `except` clauses ────────────────────
from .errors import (
    XLibraryResultError,
    ImageDecodeError,
    ImageComparisonError,
    TemplateRenderError,
    ReportGenerationError,
    DataComparisonError,
    SchemaValidationError,
    StepLoggingError,
    ApiLoggingError,
    ApiTestError,
    FileOperationError,
    ScreenshotError,
    ConfigurationError,
    ErrorMessages,
)

# ─── Config loader — useful for callers that want to inspect / override ────
from .report_config_loader import (
    DEFAULT_CONFIG,
    load_report_config,
)

__all__ = [
    "__version__",
    "XLibraryResult",
    # Errors
    "XLibraryResultError",
    "ImageDecodeError",
    "ImageComparisonError",
    "TemplateRenderError",
    "ReportGenerationError",
    "DataComparisonError",
    "SchemaValidationError",
    "StepLoggingError",
    "ApiLoggingError",
    "ApiTestError",
    "FileOperationError",
    "ScreenshotError",
    "ConfigurationError",
    "ErrorMessages",
    # Config
    "DEFAULT_CONFIG",
    "load_report_config",
]
