# -*- coding: utf-8 -*-
"""
utils/serializers.py
--------------------
JSON serialization utilities extracted from XLibraryResult.py.

Provides:
- json_serialize         : default serializer for json.dumps
                           (handles Decimal / datetime / date / timedelta)
- safe_json_dumps        : json.dumps wrapper with full type support
- convert_number_markers : recursive converter for the ":number" suffix pattern
"""

from __future__ import annotations

import json
from decimal import Decimal
from datetime import datetime, date, timedelta
from typing import Any, Optional

__all__ = [
    "json_serialize",
    "safe_json_dumps",
    "convert_number_markers",
]


def json_serialize(obj: Any) -> float | str:
    """
    Custom default serializer for json.dumps.

    Handles types not natively supported by the standard encoder:
    - Decimal   -> float
    - datetime  -> ISO 8601 string
    - date      -> ISO 8601 string
    - timedelta -> str representation

    Raises TypeError for all other unknown types (standard behaviour).
    """
    if isinstance(obj, Decimal):
        return float(obj)
    elif isinstance(obj, datetime):
        return obj.isoformat()
    elif isinstance(obj, date):
        return obj.isoformat()
    elif isinstance(obj, timedelta):
        return str(obj)
    raise TypeError(f"Object of type {obj.__class__.__name__} is not JSON serializable")


def safe_json_dumps(obj: Any, ensure_ascii: bool = False, indent: int | None = None, sort_keys: bool = False) -> str:
    """
    Safe json.dumps with Decimal, datetime, date, and timedelta support.

    This is the canonical serializer used across XLibraryResult and its extracted
    modules.  It merges the behaviour of the original ``_safe_json_dumps``
    method (main XLibraryResult.py) and the unit-test copy, which both handle the
    same set of types.

    Args:
        obj          : Object to serialize.
        ensure_ascii : Passed directly to json.dumps (default False for UTF-8).
        indent       : Indentation level passed to json.dumps.
        sort_keys    : Whether to sort dict keys; passed to json.dumps.

    Returns:
        str: JSON-encoded string.
    """
    return json.dumps(
        obj,
        ensure_ascii=ensure_ascii,
        indent=indent,
        sort_keys=sort_keys,
        default=json_serialize,
    )


def convert_number_markers(data: Any) -> Any:
    """
    Recursively convert values marked with the ``:number`` suffix to actual
    int / float values.

    Used to display clean numeric data in HTML reports.  The marker is
    sometimes injected by Robot Framework test data for type-safe round-trips.

    Examples::

        "amount": "1000.50:number"  ->  1000.5   (float)
        "count":  "100:number"      ->  100       (int)

    Args:
        data: dict, list, str, or any scalar value.

    Returns:
        The same structure with ``:number``-suffixed strings replaced by their
        numeric equivalents.  Non-matching values are returned unchanged.
    """
    if isinstance(data, dict):
        return {key: convert_number_markers(value) for key, value in data.items()}
    elif isinstance(data, list):
        return [convert_number_markers(item) for item in data]
    elif isinstance(data, str) and data.endswith(':number'):
        num_str = data[:-7]  # Remove ':number' (7 chars)
        try:
            if '.' in num_str:
                return float(num_str)
            else:
                return int(num_str)
        except ValueError:
            return num_str
    else:
        return data
