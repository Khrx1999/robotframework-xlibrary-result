# -*- coding: utf-8 -*-
"""
utils/formatters.py
--------------------
HTML / display formatting utilities extracted from XLibraryResult.py.

Provides:
- escape_html              : HTML entity escaping
- truncate_with_tooltip    : truncate long values with hover tooltip
- get_result_color         : map test result status -> Tailwind CSS colour class
- get_readable_file_size   : format byte count as human-readable string
- get_python_type_name     : map Python value -> JSON Schema type name string

Color / badge configuration constants are also exported for consumers that
need to render status badges without importing XLibraryResult directly.
"""

from __future__ import annotations

import html as _html_module
from typing import Any

from .serializers import safe_json_dumps

__all__ = [
    "escape_html",
    "truncate_with_tooltip",
    "get_result_color",
    "get_readable_file_size",
    "get_python_type_name",
    # Constants
    "RESULT_COLOR_MAP",
    "RESULT_BADGE_MAP",
    "RESULT_BORDER_MAP",
]

# ---------------------------------------------------------------------------
# Constants – status -> CSS mappings (Tailwind CSS classes)
# ---------------------------------------------------------------------------

#: Maps test result status to a Tailwind text-colour class.
RESULT_COLOR_MAP = {
    "PASS":    "text-green-500",
    "FAIL":    "text-red-500",
    "INFO":    "text-blue-500",
    "WARNING": "text-yellow-500",
}

#: Maps test result status to (badge background, badge text) Tailwind classes.
RESULT_BADGE_MAP = {
    "PASS":    ("bg-emerald-100", "text-emerald-800"),
    "FAIL":    ("bg-red-100",     "text-red-800"),
    "INFO":    ("bg-blue-100",    "text-blue-800"),
    "WARNING": ("bg-amber-100",   "text-amber-800"),
}

#: Maps test result status to a Tailwind left-border-colour class.
RESULT_BORDER_MAP = {
    "PASS":    "border-l-emerald-500",
    "FAIL":    "border-l-red-500",
    "INFO":    "border-l-blue-500",
    "WARNING": "border-l-amber-500",
}


# ---------------------------------------------------------------------------
# Functions
# ---------------------------------------------------------------------------

def escape_html(text: str) -> str:
    """
    Escape HTML special characters for safe insertion into HTML.

    Mirrors ``XLibraryResult._escape_html`` (line ~784).

    Args:
        text: Raw string to escape.

    Returns:
        str: HTML-escaped string with quotes also escaped.
    """
    return _html_module.escape(text, quote=True)


def truncate_with_tooltip(value: Any, max_length: int = 50) -> str:
    """
    Render a value as HTML — truncated if longer than *max_length*, with
    the full value available in a hover tooltip.

    Mirrors ``XLibraryResult._truncate_with_tooltip`` (line ~2092).

    Args:
        value      : Any JSON-serializable value.
        max_length : Maximum visible character count before truncation.

    Returns:
        str: HTML string (either plain escaped text or a ``<span>`` with
             ``title`` attribute).
    """
    value_str = safe_json_dumps(value)
    if len(value_str) > max_length:
        truncated = value_str[:max_length] + "..."
        tooltip_value = _html_module.escape(value_str)
        return (
            f'<span class="truncated-cell" title="{tooltip_value}" '
            f'style="cursor: help;">{_html_module.escape(truncated)}</span>'
        )
    return _html_module.escape(value_str)


def get_result_color(result: str) -> str:
    """
    Return the Tailwind CSS text-colour class for a test result status.

    Mirrors ``XLibraryResult._get_result_color`` (line ~1166).

    Args:
        result: One of "PASS", "FAIL", "INFO", "WARNING" (case-insensitive).

    Returns:
        str: Tailwind CSS class string, e.g. ``"text-green-500"``.
             Falls back to ``"text-gray-500"`` for unknown values.
    """
    return RESULT_COLOR_MAP.get(result.upper(), "text-gray-500")


def get_readable_file_size(size: float, decimal_places: int = 2) -> str:
    """
    Format a byte count as a human-readable string with appropriate unit.

    Mirrors ``XLibraryResult._get_readable_file_size`` (line ~1343).

    Args:
        size           : File size in bytes.
        decimal_places : Number of decimal places in the output (default 2).

    Returns:
        str: Human-readable file size, e.g. ``"1.23 MB"``.
    """
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size < 1024.0:
            return f"{size:.{decimal_places}f} {unit}"
        size /= 1024.0
    return f"{size:.{decimal_places}f} PB"


def get_python_type_name(value: Any) -> str:
    """
    Return the JSON Schema type name that corresponds to a Python value.

    Mirrors ``XLibraryResult._get_python_type_name`` (line ~4542).

    Args:
        value: Any Python value.

    Returns:
        str: JSON Schema type string, one of:
             ``"null"``, ``"boolean"``, ``"integer"``, ``"number"``,
             ``"string"``, ``"object"``, ``"array"``, or the Python
             ``type.__name__`` for unknown types.
    """
    if value is None:
        return "null"
    elif isinstance(value, bool):
        return "boolean"
    elif isinstance(value, int):
        return "integer"
    elif isinstance(value, float):
        return "number"
    elif isinstance(value, str):
        return "string"
    elif isinstance(value, dict):
        return "object"
    elif isinstance(value, list):
        return "array"
    return type(value).__name__
