# -*- coding: utf-8 -*-
"""
xlibrary_result/utils/__init__.py

Shared utility helpers for XLibraryResult and its extracted modules.
"""

from .serializers import json_serialize, safe_json_dumps, convert_number_markers
from .formatters import (
    escape_html,
    truncate_with_tooltip,
    get_result_color,
    get_readable_file_size,
    get_python_type_name,
    RESULT_COLOR_MAP,
    RESULT_BADGE_MAP,
    RESULT_BORDER_MAP,
)

__all__ = [
    "json_serialize",
    "safe_json_dumps",
    "convert_number_markers",
    "escape_html",
    "truncate_with_tooltip",
    "get_result_color",
    "get_readable_file_size",
    "get_python_type_name",
    "RESULT_COLOR_MAP",
    "RESULT_BADGE_MAP",
    "RESULT_BORDER_MAP",
]
