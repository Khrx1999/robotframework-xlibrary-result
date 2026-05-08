# -*- coding: utf-8 -*-
"""
modules/data_comparator.py

DataComparator — extracted from XLibraryResult.py (~lines 1977–2932).
Handles dict/list deep-diff comparison with HTML diff output for
Robot Framework step logs.

All public keyword methods delegate HTML step logging to a
``step_log_callback`` so this class has zero dependency on XLibraryResult
or any other report class.

Callback signature::

    step_log_callback(
        step_title: str,
        result: str,          # "PASS" | "FAIL" | "INFO" | "WARNING"
        text: str = "",
        description: str = "",
        screenshot: bool = False,
        attachment_path = None,
        description_is_html: bool = False,
    ) -> str  # returns step_id

Usage::

    from robotframework_xlibrary_result.modules.data_comparator import DataComparator

    def my_logger(step_title, result, text="", **kwargs):
        ...

    dc = DataComparator(step_log_callback=my_logger)
    dc.validate_dicts_of_dicts(actual, expected, "My Step")
"""

from __future__ import annotations

import json
import html
import math
import logging
import time
from decimal import Decimal
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable

from robot.api.deco import keyword  # pyright: ignore[reportMissingImports]

from ..errors import ErrorMessages as EM
from ..filters import DIFF_VIEWER_INLINE_CSS, render_diff_viewer, render_json_viewer, render_list_diff_viewer
from ..utils.formatters import truncate_with_tooltip

__all__ = ["DataComparator"]

logger = logging.getLogger(__name__)


class DataComparator:
    """
    Encapsulates all data-comparison logic previously embedded in XLibraryResult.

    Raises ``AssertionError`` on failure (Robot Framework catches these).
    Calls ``step_log_callback`` to record each comparison as an HTML step.
    """

    def __init__(self, step_log_callback: Callable[..., str] | None = None) -> None:
        """
        Args:
            step_log_callback: Callable that persists a step to the HTML
                report.  Must accept ``(step_title, result, text, **kwargs)``
                and return a step_id string.  When *None* a no-op stub is
                used (useful for unit-testing).
        """
        self._step_log = step_log_callback or self._noop_step_log
        self.last_fail_step_id: str | None = None

    # ------------------------------------------------------------------
    # Public keyword methods
    # ------------------------------------------------------------------

    @staticmethod
    def _to_str_list(value: list[str] | str | None) -> list[str] | None:
        # "a,b,c" → ["a","b","c"] | list passthrough | None → None
        if value is None:
            return None
        if isinstance(value, str):
            return [s.strip() for s in value.split(",") if s.strip()]
        return list(value)

    @keyword("Compare Dict to Dict")
    def validate_dicts_of_dicts(
        self,
        actual_data: dict[str, Any],
        expected_data: dict[str, Any],
        step_title: str,
        actual_data_from: str | None = None,
        expected_data_from: str | None = None,
        ignore_fields: list[str] | str | None = None,
        ignore_paths: list[str] | str | None = None,
        ignore_none: bool = True,
        ignore_type: bool = False,
        ignore_case: bool = False,
        max_depth: int | None = None,
    ) -> None:
        """
        Deep-diff two dictionaries and append a PASS/FAIL step to the report.

        ***| Parameters |***
        - **actual_data**: Actual dictionary
        - **expected_data**: Expected dictionary
        - **step_title**: Title for HTML report step
        - **actual_data_from**: Label for actual data source
        - **expected_data_from**: Label for expected data source
        - **ignore_fields**: Fields to ignore (list or comma-separated string เช่น ``"id,createdAt"``)
        - **ignore_paths**: JSONPath patterns to ignore (list or comma-separated string)
        - **ignore_none**: Ignore None values (default: True)
        - **ignore_type**: Ignore type differences (default: False)
        - **ignore_case**: Case-insensitive comparison (default: False)
        - **max_depth**: Maximum recursion depth (default: None = unlimited)

        ***| Create By |***
        """
        ignore_fields = self._to_str_list(ignore_fields)
        ignore_paths = self._to_str_list(ignore_paths)
        self._compare_data_structures(
            comparison_type="dicts_of_dicts",
            actual_data=actual_data,
            expected_data=expected_data,
            step_title=step_title,
            actual_data_from=actual_data_from,
            expected_data_from=expected_data_from,
            ignore_fields=ignore_fields,
            ignore_paths=ignore_paths,
            ignore_none=ignore_none,
            ignore_type=ignore_type,
            ignore_case=ignore_case,
            max_depth=max_depth,
        )

    @keyword("Compare List of Dict to List of Dict")
    def validate_lists_of_lists(
        self,
        actual_data: list[Any],
        expected_data: list[Any],
        step_title: str,
        actual_data_from: str | None = None,
        expected_data_from: str | None = None,
        ignore_fields: list[str] | str | None = None,
        ignore_paths: list[str] | str | None = None,
        ignore_indexes: list[int] | str | None = None,
        ignore_none: bool = True,
        ignore_type: bool = False,
        ignore_case: bool = False,
        max_depth: int | None = None,
    ) -> None:
        """
        Deep-diff two lists element-by-element and append a PASS/FAIL step.

        ***| Parameters |***
        - **actual_data**: Actual list
        - **expected_data**: Expected list
        - **step_title**: Title for HTML report step
        - **actual_data_from**: Label for actual data source
        - **expected_data_from**: Label for expected data source
        - **ignore_fields**: Fields to ignore (list or comma-separated string เช่น ``"id,createdAt"``)
        - **ignore_paths**: JSONPath patterns to ignore (list or comma-separated string)
        - **ignore_indexes**: Indexes to ignore (comma-separated string or list)
        - **ignore_none**: Ignore None values (default: True)
        - **ignore_type**: Ignore type differences (default: False)
        - **ignore_case**: Case-insensitive comparison (default: False)
        - **max_depth**: Maximum recursion depth (default: None = unlimited)

        ***| Create By |***
        """
        ignore_fields = self._to_str_list(ignore_fields)
        ignore_paths = self._to_str_list(ignore_paths)
        self._compare_data_structures(
            comparison_type="lists_of_lists",
            actual_data=actual_data,
            expected_data=expected_data,
            step_title=step_title,
            actual_data_from=actual_data_from,
            expected_data_from=expected_data_from,
            ignore_fields=ignore_fields,
            ignore_paths=ignore_paths,
            ignore_indexes=ignore_indexes,
            ignore_none=ignore_none,
            ignore_type=ignore_type,
            ignore_case=ignore_case,
            max_depth=max_depth,
        )

    @keyword("Compare Dict to List of Dict")
    def validate_dict_in_list(
        self,
        actual_data: dict[str, Any],
        expected_list: list[dict[str, Any]],
        step_title: str,
        actual_data_from: str | None = None,
        expected_data_from: str | None = None,
        match_by_key: str | None = None,
        ignore_fields: list[str] | str | None = None,
        ignore_paths: list[str] | str | None = None,
        ignore_none: bool = True,
        ignore_type: bool = False,
        ignore_case: bool = False,
        max_depth: int | None = None,
    ) -> None:
        """
        Search for a matching dictionary in a list and compare it.

        ***| Parameters |***
        - **actual_data**: Actual dictionary to find and compare
        - **expected_list**: List of expected dictionaries to search in
        - **step_title**: Title for HTML report step
        - **actual_data_from**: Label for actual data source
        - **expected_data_from**: Label for expected data source
        - **match_by_key**: Key to use for matching (if None, finds best match)
        - **ignore_fields**: Fields to ignore (list or comma-separated string เช่น ``"id,createdAt"``)
        - **ignore_paths**: JSONPath patterns to ignore (list or comma-separated string)
        - **ignore_none**: Ignore None values (default: True)
        - **ignore_type**: Ignore type differences (default: False)
        - **ignore_case**: Case-insensitive comparison (default: False)
        - **max_depth**: Maximum recursion depth (default: None = unlimited)

        ***| Create By |***
        """
        if not isinstance(actual_data, dict):
            logger.error(EM.DATA_ACTUAL_NOT_DICT)
            raise TypeError(EM.DATA_ACTUAL_NOT_DICT)
        if not isinstance(expected_list, list) or not all(isinstance(item, dict) for item in expected_list):
            logger.error(EM.DATA_EXPECTED_NOT_LIST_OF_DICT)
            raise TypeError(EM.DATA_EXPECTED_NOT_LIST_OF_DICT)

        # Normalize Decimal to float ONLY when ignore_type=True
        if ignore_type:
            actual_data = self._normalize_decimal(actual_data)
            expected_list = [self._normalize_decimal(item) for item in expected_list]

        ignore_fields = self._to_str_list(ignore_fields) or []
        ignore_paths = self._to_str_list(ignore_paths) or []

        differences = []
        matched_index = None
        start_time_total = time.time()
        match_found = False

        # --- Path A: match by explicit key ---
        if match_by_key:
            match_value = actual_data.get(match_by_key)
            if match_value is None:
                raise AssertionError(EM.DATA_KEY_NOT_FOUND.format(key=match_by_key))

            for idx, exp_data in enumerate(expected_list):
                exp_value = exp_data.get(match_by_key)
                if ignore_case and isinstance(match_value, str) and isinstance(exp_value, str):
                    if match_value.lower() == exp_value.lower():
                        matched_index = idx
                        break
                elif str(exp_value) == str(match_value):
                    matched_index = idx
                    break

            if matched_index is None:
                raise AssertionError(EM.DATA_NO_MATCH_FOUND.format(key=match_by_key, value=match_value))

            temp_diff = []
            self._compare_dicts(
                actual_data,
                expected_list[matched_index],
                temp_diff,
                path="",
                ignore_fields=ignore_fields,
                ignore_paths=ignore_paths,
                ignore_none=ignore_none,
                ignore_type=ignore_type,
                ignore_case=ignore_case,
            )

            if not temp_diff:
                end_time_total = time.time()
                total_time = end_time_total - start_time_total
                actual_title = f"Actual Data ({actual_data_from})" if actual_data_from else "Actual Data"
                expected_title = f"Expected Data ({expected_data_from})" if expected_data_from else "Expected Data"
                diff_data = self._build_diff_data(
                    actual_data=actual_data,
                    expected_data=expected_list[matched_index],
                    differences=[],
                    ignore_fields=ignore_fields or [],
                    ignore_paths=ignore_paths or [],
                    actual_label=actual_title,
                    expected_label=expected_title,
                )
                description_html = str(render_diff_viewer(diff_data))
                _text_a = f"Match found by key {match_by_key}='{match_value}' at index {matched_index} ({total_time:.4f}s)"
                self._step_log(
                    step_title,
                    "PASS",
                    text=_text_a,
                    description=description_html,
                    screenshot=False,
                    attachment_path=None,
                    description_is_html=True,
                    step_type="compare",
                    diff_data=diff_data,
                )
                self._log_html_to_robot(description_html, step_title, "PASS", _text_a)
                return
            else:
                differences.append((matched_index, temp_diff))
                # Fall through to failure reporting below

        # --- Path B: parallel search across all entries ---
        try:
            if not match_by_key:
                with ThreadPoolExecutor(max_workers=10) as executor:
                    future_to_index = {
                        executor.submit(
                            self._compare_single_dict,
                            actual_data,
                            exp_data,
                            ignore_fields,
                            ignore_paths,
                            ignore_none,
                            ignore_type,
                            ignore_case,
                        ): index
                        for index, exp_data in enumerate(expected_list)
                    }

                    for future in as_completed(future_to_index):
                        index = future_to_index[future]
                        try:
                            temp_diff = future.result()
                            if not temp_diff and not match_found:
                                matched_index = index
                                match_found = True
                                end_time_total = time.time()
                                total_time = end_time_total - start_time_total

                                actual_title = (
                                    f"Actual Data ({actual_data_from})" if actual_data_from else "Actual Data"
                                )
                                expected_title = (
                                    f"Expected Data ({expected_data_from})" if expected_data_from else "Expected Data"
                                )
                                diff_data = self._build_diff_data(
                                    actual_data=actual_data,
                                    expected_data=expected_list[matched_index],
                                    differences=[],
                                    ignore_fields=ignore_fields or [],
                                    ignore_paths=ignore_paths or [],
                                    actual_label=actual_title,
                                    expected_label=expected_title,
                                )
                                description_html = str(render_diff_viewer(diff_data))
                                _text_b = f"Match found at index {matched_index} ({total_time:.4f}s)"
                                self._step_log(
                                    step_title,
                                    "PASS",
                                    text=_text_b,
                                    description=description_html,
                                    screenshot=False,
                                    attachment_path=None,
                                    description_is_html=True,
                                    step_type="compare",
                                    diff_data=diff_data,
                                )
                                self._log_html_to_robot(description_html, step_title, "PASS", _text_b)
                                executor.shutdown(wait=False)
                                break
                        except Exception as exc:
                            logger.error(f"Comparison at index {index} generated an exception: {exc}", exc_info=True)

                if matched_index is not None:
                    return

                end_time_total = time.time()
                total_time = end_time_total - start_time_total
                for index, exp_data in enumerate(expected_list):
                    temp_diff = []
                    self._compare_dicts(
                        actual_data,
                        exp_data,
                        temp_diff,
                        path="",
                        ignore_fields=ignore_fields,
                        ignore_paths=ignore_paths,
                        ignore_none=ignore_none,
                        ignore_type=ignore_type,
                        ignore_case=ignore_case,
                    )
                    if temp_diff:
                        differences.append((index, temp_diff))

            total_time = time.time() - start_time_total
            closest_idx, closest_diffs = min(differences, key=lambda x: len(x[1]))
            actual_label = f"Actual Data ({actual_data_from})" if actual_data_from else "Actual Data"
            _src = f" ({expected_data_from})" if expected_data_from else ""
            expected_label = f"Closest Match — index {closest_idx} of {len(expected_list)}{_src}"
            diff_data = self._build_diff_data(
                actual_data=actual_data,
                expected_data=expected_list[closest_idx],
                differences=closest_diffs,
                ignore_fields=ignore_fields or [],
                ignore_paths=ignore_paths or [],
                actual_label=actual_label,
                expected_label=expected_label,
            )
            description_html = str(render_diff_viewer(diff_data))
            _text_fail = (
                f"No exact match in {len(expected_list)} items."
                f" Closest match at index {closest_idx} ({len(closest_diffs)} difference(s))."
                f" Total time: {total_time:.4f}s"
            )
            step_id = self._step_log(
                step_title,
                "FAIL",
                text=_text_fail,
                description=description_html,
                screenshot=True,
                attachment_path=None,
                description_is_html=True,
                step_type="compare",
                diff_data=diff_data,
            )
            self.last_fail_step_id = step_id
            self._log_html_to_robot(description_html, step_title, "FAIL", _text_fail)
            raise AssertionError(EM.DATA_VALIDATION_FAILED)

        except Exception as exc:
            logger.error(f"Comparison generated an exception: {exc}", exc_info=True)
            raise

    @keyword("VALIDATE RESPONSE WITH HTML")
    def validate_response_with_html(
        self,
        response: dict[str, Any] | list | str,
        status_code: int | str,
        expected_response: dict[str, Any],
        step_title: str = "Validate API Response Status Code And Message",
    ) -> None:
        """
        Validate API response fields against expected values and log result.

        Raises AssertionError if any field does not match.

        Args:
            response: Actual API response (dict, list, or plain string).
                Non-dict responses skip field validation — only status_code is checked.
            status_code: Actual HTTP status code.
            expected_response: Dict of expected key/value pairs (may include
                ``status_code``).
            step_title: Title for the HTML step log entry.
        """
        if not isinstance(response, dict):
            response = {}

        errors = []

        filtered_response = {"status_code": status_code}
        for key in expected_response:
            if key == "status_code":
                continue
            if key in response:
                filtered_response[key] = response[key]
            else:
                filtered_response[key] = None

        for key, expected_value in expected_response.items():
            actual_value = filtered_response.get(key)
            if actual_value != expected_value:
                errors.append(
                    EM.DATA_FIELD_MISMATCH.format(field=key, actual=actual_value, expected=expected_value)
                )

        if errors:
            import re
            differences_rows = ""
            for error in errors:
                match = re.match(r"ค่า (.+?) ไม่ตรงกัน: ได้รับ (.+?) คาดหวัง (.+)", error)
                if match:
                    path, actual, exp = match.groups()
                    differences_rows += f"""
                        <tr class="border-b">
                            <td class="px-6 py-4 font-mono"><code>{path}</code></td>
                            <td class="px-6 py-4 text-red-500 font-mono">{json.dumps(exp, ensure_ascii=False)}</td>
                            <td class="px-6 py-4 text-red-500 font-mono">{json.dumps(actual, ensure_ascii=False)}</td>
                        </tr>
                    """

            # Build structured diff from mismatched keys (keys where actual ≠ expected)
            response_differences = [
                (key, expected_response[key], filtered_response.get(key))
                for key in expected_response
                if filtered_response.get(key) != expected_response[key]
            ]
            diff_data_fail = self._build_diff_data(
                actual_data=filtered_response,
                expected_data=expected_response,
                differences=response_differences,
                ignore_fields=[],
                ignore_paths=[],
                actual_label="Actual Data (Filtered)",
                expected_label="Expected Data",
            )
            description_html = str(render_diff_viewer(diff_data_fail))
            step_id = self._step_log(
                step_title,
                "FAIL",
                text="Validation failed: See differences",
                description=description_html,
                screenshot=True,
                attachment_path=None,
                description_is_html=True,
                step_type="compare",
                diff_data=diff_data_fail,
            )
            self.last_fail_step_id = step_id
            self._log_html_to_robot(description_html, step_title, "FAIL", "Validation failed: See differences")

            error_message = "\n".join(errors)
            logging.error(f"การตรวจสอบไม่ผ่าน พบข้อผิดพลาดดังนี้\n{error_message}")
            raise AssertionError(f"การตรวจสอบไม่ผ่าน:\n{error_message}")

        else:
            diff_data_pass = self._build_diff_data(
                actual_data=filtered_response,
                expected_data=expected_response,
                differences=[],
                ignore_fields=[],
                ignore_paths=[],
                actual_label="Actual Data (Filtered)",
                expected_label="Expected Data",
            )
            description_html = str(render_diff_viewer(diff_data_pass))
            self._step_log(
                step_title,
                "PASS",
                text="Validation Successful: Actual Data Matches Expected Data",
                description=description_html,
                screenshot=False,
                attachment_path=None,
                description_is_html=True,
                step_type="compare",
                diff_data=diff_data_pass,
            )
            self._log_html_to_robot(description_html, step_title, "PASS", "Validation Successful: Actual Data Matches Expected Data")
            logging.info("การตรวจสอบผ่านเรียบร้อย.")

    # ------------------------------------------------------------------
    # Private: comparison dispatcher
    # ------------------------------------------------------------------

    def _compare_data_structures(
        self,
        comparison_type: str,
        actual_data: Any,
        expected_data: Any,
        step_title: str,
        actual_data_from: str | None = None,
        expected_data_from: str | None = None,
        ignore_fields: list[str] | None = None,
        ignore_paths: list[str] | None = None,
        ignore_indexes: list[int] | str | None = None,
        ignore_none: bool = True,
        ignore_type: bool = False,
        ignore_case: bool = False,
        max_depth: int | None = None,
    ) -> None:
        """
        Internal dispatcher for dicts_of_dicts and lists_of_lists comparisons.
        Records a PASS or FAIL step via the step_log_callback.
        """
        # Normalize Decimal to float ONLY when ignore_type=True
        if ignore_type:
            actual_data = self._normalize_decimal(actual_data)
            expected_data = self._normalize_decimal(expected_data)

        differences = []
        try:
            if comparison_type == "dicts_of_dicts":
                self._compare_dicts(
                    actual_data,
                    expected_data,
                    differences,
                    path="",
                    ignore_fields=ignore_fields,
                    ignore_paths=ignore_paths,
                    ignore_none=ignore_none,
                    ignore_type=ignore_type,
                    ignore_case=ignore_case,
                )
            elif comparison_type == "lists_of_lists":
                self._compare_lists(
                    actual_data,
                    expected_data,
                    differences,
                    path="",
                    ignore_fields=ignore_fields,
                    ignore_paths=ignore_paths,
                    ignore_indexes=ignore_indexes,
                    ignore_none=ignore_none,
                    ignore_type=ignore_type,
                    ignore_case=ignore_case,
                    max_depth=max_depth,
                    current_depth=0,
                )
            else:
                logger.error(EM.DATA_COMPARISON_TYPE_UNKNOWN.format(comparison_type=comparison_type))
                raise ValueError(EM.DATA_COMPARISON_TYPE_UNKNOWN.format(comparison_type=comparison_type))

            diff_data = self._build_diff_data(
                actual_data=actual_data,
                expected_data=expected_data,
                differences=differences,
                ignore_fields=ignore_fields or [],
                ignore_paths=ignore_paths or [],
                actual_label=f"Actual Data ({actual_data_from})" if actual_data_from else "Actual Data",
                expected_label=f"Expected Data ({expected_data_from})" if expected_data_from else "Expected Data",
            )

            if differences:
                differences_rows = self._generate_differences_rows(differences)
                description_html = self._generate_description_html(
                    differences_rows, expected_data, actual_data, expected_data_from, actual_data_from,
                    diff_data=diff_data,
                )
                step_id = self._step_log(
                    step_title,
                    "FAIL",
                    text="Validation failed: See differences",
                    description=description_html,
                    screenshot=True,
                    attachment_path=None,
                    description_is_html=True,
                    step_type="compare",
                    diff_data=diff_data,
                )
                self.last_fail_step_id = step_id
                self._log_html_to_robot(description_html, step_title, "FAIL", "Validation failed: See differences")
            else:
                _renderer = render_list_diff_viewer if diff_data.get("is_list_of_dicts") else render_diff_viewer
                description_html = str(_renderer(diff_data))
                self._step_log(
                    step_title,
                    "PASS",
                    text="Validation passed: No differences found",
                    description=description_html,
                    screenshot=False,
                    attachment_path=None,
                    description_is_html=True,
                    step_type="compare",
                    diff_data=diff_data,
                )
                self._log_html_to_robot(description_html, step_title, "PASS", "Validation passed: No differences found")
        except Exception as e:
            logger.error(f"Failed to compare data structures: {e}", exc_info=True)
            raise

    # ------------------------------------------------------------------
    # Private: structured diff data builder (v2 report)
    # ------------------------------------------------------------------

    def _build_diff_data(
        self,
        actual_data: Any,
        expected_data: Any,
        differences: list[tuple[str, Any, Any]],
        ignore_fields: list[str],
        ignore_paths: list[str],
        actual_label: str = "Actual Data",
        expected_label: str = "Expected Data",
    ) -> dict[str, Any]:
        """Build a structured diff dict for use by the v2 HTML templates.

        Returns a dict with:
            diff_rows       — flat list of per-field comparison results (top-level keys only).
            matched_count   — number of matched fields.
            mismatched_count— number of mismatched fields.
            ignored_count   — number of ignored fields.
            expected_json   — JSON string of expected_data.
            actual_json     — JSON string of actual_data.
            expected_label  — display label for expected column.
            actual_label    — display label for actual column.
            ignore_fields   — list of ignored field names.
            error_message   — first mismatch description, or None on pass.
        """
        mismatch_paths = {d[0] for d in differences}
        all_ignore = set(ignore_fields) | set(ignore_paths)

        diff_rows: list[dict[str, Any]] = []

        # Build rows from top-level keys of expected_data (dict comparison)
        if isinstance(expected_data, dict):
            seen: set[str] = set()
            for key in expected_data:
                seen.add(key)
                if key in all_ignore:
                    diff_rows.append({"key": key, "expected": None, "actual": None, "status": "ignored", "type_diff": None})
                    continue
                exp_val = expected_data.get(key)
                act_val = actual_data.get(key) if isinstance(actual_data, dict) else None
                # Check if this key or any nested path under it mismatched
                is_mismatch = key in mismatch_paths or any(p.startswith(f"{key}.") or p.startswith(f"{key}[") for p in mismatch_paths)
                if is_mismatch:
                    # Find exact mismatch entry for this key
                    exact = next((d for d in differences if d[0] == key), None)
                    if exact:
                        exp_val, act_val = exact[1], exact[2]
                    type_diff = f"{type(exp_val).__name__} vs {type(act_val).__name__}" if type(exp_val) is not type(act_val) else None
                    diff_rows.append({"key": key, "expected": exp_val, "actual": act_val, "status": "mismatch", "type_diff": type_diff})
                else:
                    diff_rows.append({"key": key, "expected": exp_val, "actual": act_val, "status": "match", "type_diff": None})

        elif isinstance(expected_data, list):
            actual_as_list = actual_data if isinstance(actual_data, list) else []
            max_len = max(len(expected_data), len(actual_as_list))

            for idx in range(max_len):
                idx_key = f"[{idx}]"
                has_exp = idx < len(expected_data)
                has_act = idx < len(actual_as_list)
                exp_val = expected_data[idx] if has_exp else None
                act_val = actual_as_list[idx] if has_act else None

                if not has_exp or not has_act:
                    # Extra / missing element
                    diff_rows.append({"key": idx_key, "expected": exp_val, "actual": act_val, "status": "mismatch", "type_diff": None, "field_diff": None})
                else:
                    is_mismatch = any(
                        p == idx_key or p.startswith(f"{idx_key}.") or p.startswith(f"{idx_key}[")
                        for p in mismatch_paths
                    )
                    status = "mismatch" if is_mismatch else "match"
                    type_diff = (
                        f"{type(exp_val).__name__} vs {type(act_val).__name__}"
                        if type(exp_val) is not type(act_val) else None
                    )
                    # Compute field-level diff when both items are dicts
                    field_diff: list[dict[str, Any]] | None = None
                    if isinstance(exp_val, dict) and isinstance(act_val, dict):
                        field_diff = []
                        for fk in dict.fromkeys(list(exp_val.keys()) + list(act_val.keys())):
                            fexp = exp_val.get(fk)
                            fact = act_val.get(fk)
                            field_path = f"{idx_key}.{fk}"
                            is_field_mismatch = field_path in mismatch_paths or any(
                                p.startswith(f"{field_path}.") or p.startswith(f"{field_path}[")
                                for p in mismatch_paths
                            )
                            ftype_diff = (
                                f"{type(fexp).__name__} vs {type(fact).__name__}"
                                if type(fexp) is not type(fact) else None
                            )
                            field_diff.append({
                                "key": fk,
                                "expected": fexp,
                                "actual": fact,
                                "status": "mismatch" if is_field_mismatch else "match",
                                "type_diff": ftype_diff,
                            })
                    diff_rows.append({"key": idx_key, "expected": exp_val, "actual": act_val, "status": status, "type_diff": type_diff, "field_diff": field_diff})

        matched_count = sum(1 for r in diff_rows if r["status"] == "match")
        mismatched_count = sum(1 for r in diff_rows if r["status"] == "mismatch")
        ignored_count = sum(1 for r in diff_rows if r["status"] == "ignored")

        error_message: str | None = None
        if differences:
            path, exp, act = differences[0]
            error_message = f'Field "{path}": Expected {json.dumps(exp, default=str)}, Actual {json.dumps(act, default=str)}'

        try:
            expected_json = json.dumps(expected_data, indent=2, ensure_ascii=False, default=str)
        except Exception:
            expected_json = str(expected_data)
        try:
            actual_json = json.dumps(actual_data, indent=2, ensure_ascii=False, default=str)
        except Exception:
            actual_json = str(actual_data)

        is_list_of_dicts = isinstance(expected_data, list) and any(r.get("field_diff") is not None for r in diff_rows)

        return {
            "diff_rows": diff_rows,
            "matched_count": matched_count,
            "mismatched_count": mismatched_count,
            "ignored_count": ignored_count,
            "expected_json": expected_json,
            "actual_json": actual_json,
            "expected_label": expected_label,
            "actual_label": actual_label,
            "ignore_fields": list(ignore_fields),
            "ignore_paths": list(ignore_paths),
            "error_message": error_message,
            "is_list_of_dicts": is_list_of_dicts,
        }

    # ------------------------------------------------------------------
    # Private: HTML generation helpers
    # ------------------------------------------------------------------

    def _generate_differences_rows(self, differences: list[tuple[str, Any, Any]]) -> str:
        """Build HTML <tr> rows for each diff tuple (path, expected, actual)."""
        differences_rows = ""
        for diff in differences:
            path, exp_val, act_val = diff
            exp_display = truncate_with_tooltip(exp_val)
            act_display = truncate_with_tooltip(act_val)
            differences_rows += (
                f'<tr class="dr mis">'
                f'<td class="dr-key"><code>{html.escape(path)}</code></td>'
                f'<td class="dr-exp">{exp_display}</td>'
                f'<td class="dr-act">{act_display}</td>'
                f'</tr>'
            )
        return differences_rows

    def _generate_description_html(
        self,
        differences_rows: str,
        expected_data: Any,
        actual_data: Any,
        expected_data_from: str | None = None,
        actual_data_from: str | None = None,
        diff_data: dict | None = None,
    ) -> str:
        """Build the full diff HTML block.

        When *diff_data* is provided (structured dict from :meth:`_build_diff_data`),
        renders a 3-mode interactive viewer (Table / JSON / Inline) via
        :func:`render_diff_viewer`.  Falls back to the legacy 2-panel layout
        for call-sites that do not yet supply *diff_data*.
        """
        if diff_data is not None:
            _renderer = render_list_diff_viewer if diff_data.get("is_list_of_dicts") else render_diff_viewer
            return str(_renderer(diff_data))

        # Legacy fallback — retained for call-sites that pass raw differences_rows
        def _serializer(o):
            if isinstance(o, Decimal):
                return float(o)
            elif isinstance(o, datetime):
                return o.isoformat()
            raise TypeError(f"Object of type {o.__class__.__name__} is not JSON serializable")

        expected_json = json.dumps(expected_data, indent=4, ensure_ascii=False, sort_keys=True, default=_serializer)
        actual_json = json.dumps(actual_data, indent=4, ensure_ascii=False, sort_keys=True, default=_serializer)

        expected_title = f"Expected Data ({expected_data_from})" if expected_data_from else "Expected Data"
        actual_title = f"Actual Data ({actual_data_from})" if actual_data_from else "Actual Data"

        exp_viewer = render_json_viewer(expected_json, title=expected_title)
        act_viewer = render_json_viewer(actual_json, title=actual_title)

        return (
            f'<div class="dv-legacy">'
            f'<div class="dv-sum-hdr">Differences Found:</div>'
            f'<div class="dv-scroll">'
            f'<table class="dv-tbl">'
            f'<thead><tr>'
            f'<th>Path</th><th>{expected_title}</th><th>{actual_title}</th>'
            f'</tr></thead>'
            f'<tbody>{differences_rows}</tbody>'
            f'</table>'
            f'</div>'
            f'<div class="dv-json-pair">'
            f'<div class="dv-json-col">{exp_viewer}</div>'
            f'<div class="dv-json-col">{act_viewer}</div>'
            f'</div>'
            f'</div>'
        )

    # ------------------------------------------------------------------
    # Private: core comparison logic
    # ------------------------------------------------------------------

    def _compare_single_dict(self, actual_data: dict[str, Any], exp_data: dict[str, Any], ignore_fields: list[str], ignore_paths: list[str], ignore_none: bool, ignore_type: bool, ignore_case: bool = False) -> list[tuple[str, Any, Any]]:
        """Run _compare_dicts in a thread-pool context; returns diff list."""
        temp_diff = []
        self._compare_dicts(
            actual_data,
            exp_data,
            temp_diff,
            path="",
            ignore_fields=ignore_fields,
            ignore_paths=ignore_paths,
            ignore_none=ignore_none,
            ignore_type=ignore_type,
            ignore_case=ignore_case,
        )
        return temp_diff

    def _normalize_decimal(self, value: Any) -> Any:
        """Recursively convert Decimal and datetime to JSON-serializable types."""
        if isinstance(value, Decimal):
            return float(value)
        elif isinstance(value, datetime):
            return value.isoformat()
        elif isinstance(value, dict):
            return {k: self._normalize_decimal(v) for k, v in value.items()}
        elif isinstance(value, list):
            return [self._normalize_decimal(item) for item in value]
        return value

    def _compare_values(self, actual_value: Any, expected_value: Any, ignore_type: bool = False, ignore_case: bool = False) -> bool:
        """Compare two scalar values with optional type-coercion and case-folding."""
        # Normalize Decimal types before comparison
        if isinstance(actual_value, Decimal):
            actual_value = float(actual_value)
        if isinstance(expected_value, Decimal):
            expected_value = float(expected_value)

        if ignore_type:
            if isinstance(actual_value, bool) and isinstance(expected_value, bool):
                return actual_value == expected_value
            try:
                a = float(actual_value)
                b = float(expected_value)
                return math.isclose(a, b)
            except (ValueError, TypeError):
                return str(actual_value).lower() == str(expected_value).lower()
        elif ignore_case and isinstance(actual_value, str) and isinstance(expected_value, str):
            return actual_value.lower() == expected_value.lower()
        else:
            return actual_value == expected_value

    @staticmethod
    def _path_is_ignored(candidate: str, ignore_paths: list[str]) -> bool:
        """Return True if *candidate* matches any entry in *ignore_paths*.

        Boundary-aware: ``ignore_paths=["name"]`` skips ``name`` and ``name.first``
        and ``name[0]`` — but NOT ``name2`` or ``nameSuffix``. The previous
        ``startswith`` implementation silently dropped sibling keys whose name
        merely shared a prefix with the ignored path, producing false PASS results.
        """
        for ip in ignore_paths:
            if candidate == ip or candidate.startswith(ip + ".") or candidate.startswith(ip + "["):
                return True
        return False

    def _compare_dicts(
        self, actual: dict[str, Any], expected: dict[str, Any], differences: list[tuple[str, Any, Any]], path: str = "",
        ignore_fields: list[str] | None = None, ignore_paths: list[str] | None = None, ignore_none: bool = True, ignore_type: bool = False,
        ignore_case: bool = False,
    ) -> None:
        """Recursively compare two dicts, appending (path, expected, actual) tuples to differences."""
        if ignore_fields is None:
            ignore_fields = []
        if ignore_paths is None:
            ignore_paths = []

        all_keys = set(actual.keys()) | set(expected.keys())

        for key in all_keys:
            new_path = f"{path}.{key}" if path else key

            if key in ignore_fields:
                continue
            if self._path_is_ignored(new_path, ignore_paths):
                continue

            if key not in actual:
                differences.append((new_path, expected.get(key, None), None))
                continue
            if key not in expected:
                differences.append((new_path, None, actual.get(key, None)))
                continue

            a_val = actual[key]
            e_val = expected[key]

            if ignore_none and (a_val is None or e_val is None):
                continue

            if isinstance(a_val, dict) and isinstance(e_val, dict):
                self._compare_dicts(
                    a_val, e_val, differences, new_path,
                    ignore_fields, ignore_paths, ignore_none, ignore_type,
                    ignore_case=ignore_case,
                )
            elif isinstance(a_val, list) and isinstance(e_val, list):
                self._compare_lists(
                    a_val, e_val, differences, new_path,
                    ignore_fields, ignore_paths, ignore_none=ignore_none, ignore_type=ignore_type,
                    ignore_case=ignore_case,
                )
            else:
                if not self._compare_values(a_val, e_val, ignore_type=ignore_type, ignore_case=ignore_case):
                    differences.append((new_path, e_val, a_val))

    def _compare_lists(
        self,
        actual_list: list[Any],
        expected_list: list[Any],
        differences: list[tuple[str, Any, Any]],
        path: str = "",
        ignore_fields: list[str] | None = None,
        ignore_paths: list[str] | None = None,
        ignore_indexes: list[int] | str | None = None,
        ignore_none: bool = True,
        ignore_type: bool = False,
        ignore_case: bool = False,
        max_depth: int | None = None,
        current_depth: int = 0,
    ) -> None:
        """Recursively compare two lists element-by-element."""
        if ignore_fields is None:
            ignore_fields = []
        if ignore_paths is None:
            ignore_paths = []

        # Parse ignore_indexes
        ignore_idx_set = set()
        if ignore_indexes:
            if isinstance(ignore_indexes, str):
                ignore_idx_set = {int(x.strip()) for x in ignore_indexes.split(",") if x.strip().isdigit()}
            elif isinstance(ignore_indexes, list):
                ignore_idx_set = {int(x) for x in ignore_indexes}

        # Check max_depth
        if max_depth is not None and current_depth >= max_depth:
            return

        # When the two lists differ in length, the divergence is acceptable
        # ONLY if every "extra" index is in ignore_idx_set. Otherwise the
        # remaining elements would be silently dropped from comparison —
        # a textbook silent failure (PASS for missing data). Previous code
        # always failed here regardless of ignore_indexes; new code respects it.
        if len(actual_list) != len(expected_list):
            shorter = min(len(actual_list), len(expected_list))
            longer = max(len(actual_list), len(expected_list))
            extra_indexes = set(range(shorter, longer))
            if not extra_indexes.issubset(ignore_idx_set):
                differences.append((path, expected_list, actual_list))
                return

        for i, (e_val, a_val) in enumerate(zip(expected_list, actual_list)):
            if i in ignore_idx_set:
                continue

            new_path = f"{path}[{i}]" if path else f"[{i}]"

            if ignore_none and (a_val is None or e_val is None):
                continue

            if isinstance(e_val, dict) and isinstance(a_val, dict):
                self._compare_dicts(
                    a_val, e_val, differences, new_path,
                    ignore_fields, ignore_paths, ignore_none, ignore_type,
                    ignore_case=ignore_case,
                )
            elif isinstance(e_val, list) and isinstance(a_val, list):
                self._compare_lists(
                    a_val, e_val, differences, new_path,
                    ignore_fields, ignore_paths, ignore_indexes, ignore_none, ignore_type,
                    ignore_case, max_depth, current_depth + 1,
                )
            else:
                if not self._compare_values(a_val, e_val, ignore_type=ignore_type, ignore_case=ignore_case):
                    differences.append((new_path, e_val, a_val))

    # ------------------------------------------------------------------
    # Private: stub
    # ------------------------------------------------------------------

    @staticmethod
    def _noop_step_log(step_title: str, result: str, text: str = "", **kwargs: Any) -> str:
        """No-op callback used when no step_log_callback is provided."""
        logger.debug(f"[noop_step_log] {result} | {step_title} | {text}")
        return f"noop-{step_title}"

    def _log_html_to_robot(self, description_html: str, step_title: str, result: str, text: str = "") -> None:
        """Write comparison HTML to Robot Framework log.html via robot.api.logger.

        This bridges Result.html (step_log) with log.html so testers can see
        diff viewers in both reports. Silently no-ops outside Robot context.
        """
        try:
            from robot.api import logger as robot_logger  # noqa: PLC0415  # pyright: ignore[reportMissingImports]

            icon = "✓" if result == "PASS" else "✗"
            summary = f"{icon} [{result}] {step_title}"
            if text:
                summary += f" — {text}"
            full_html = f"{DIFF_VIEWER_INLINE_CSS}<p><b>{summary}</b></p>{description_html}"
            robot_logger.info(full_html, html=True)
        except Exception:  # noqa: BLE001
            pass  # ไม่ crash ถ้าอยู่นอก Robot context
