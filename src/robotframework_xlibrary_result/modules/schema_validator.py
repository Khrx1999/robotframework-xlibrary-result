# -*- coding: utf-8 -*-
"""
modules/schema_validator.py
----------------------------
JSON Schema validation extracted from XLibraryResult.py (~lines 4331-4736).

Class
-----
SchemaValidator
    Standalone class that validates JSON data against a JSON Schema and
    renders a rich HTML tree into the Robot Framework log via a caller-
    supplied *step_log_callback*.

Usage
-----
The caller (typically XLibraryResult itself) passes ``step_log_callback`` so that
this module has no import dependency on XLibraryResult::

    from robotframework_xlibrary_result.modules.schema_validator import SchemaValidator

    validator = SchemaValidator(step_log_callback=self.append_step_to_list)
    validator.validate_json_schema(data, schema, step_title)
"""

from __future__ import annotations

import json
import os
import re
import time
import logging
from collections import defaultdict
from typing import Any, Callable, Optional

from robot.api.deco import keyword  # pyright: ignore[reportMissingImports]

from ..errors import ErrorMessages as EM, SchemaValidationError
from ..utils.formatters import escape_html, get_python_type_name
from ..utils.serializers import safe_json_dumps

__all__ = ["SchemaValidator"]

# ---------------------------------------------------------------------------
# Optional dependency: jsonschema
# ---------------------------------------------------------------------------
try:
    from jsonschema import Draft7Validator
    JSONSCHEMA_AVAILABLE = True
except ImportError:
    JSONSCHEMA_AVAILABLE = False

# ---------------------------------------------------------------------------
# Optional third-party validator: CustomSchemaValidator
#
# Some teams ship an in-house ``CustomSchemaValidator`` module on their
# Python path. When importable, this library will use it in preference to
# the bundled ``jsonschema.Draft7Validator``. When it is not installed —
# the common case — the standard validator handles everything.
# ---------------------------------------------------------------------------
try:
    from CustomSchemaValidator import (  # type: ignore
        CustomSchemaValidator as _CustomSchemaValidator,
        ValidationResult,
    )
    CUSTOM_VALIDATOR_AVAILABLE = True
except ImportError:
    CUSTOM_VALIDATOR_AVAILABLE = False


# ---------------------------------------------------------------------------
# SchemaValidator class
# ---------------------------------------------------------------------------

class SchemaValidator:
    """
    Validates JSON data against a JSON Schema and appends a rich HTML step to
    the Robot Framework log.

    The ``step_log_callback`` argument must accept the same signature as
    ``XLibraryResult.append_step_to_list``::

        callback(step_title, result, description, screenshot, attachment_path,
                 description_is_html)

    If *step_log_callback* is ``None`` the validation still runs and raises on
    failure — it simply does not append any HTML step.
    """

    def __init__(self, step_log_callback: Callable[..., None] | None = None) -> None:
        """
        Args:
            step_log_callback: Callable used to append a step to the HTML
                               report.  Signature mirrors
                               ``XLibraryResult.append_step_to_list``.
        """
        self._step_log_callback = step_log_callback
        self.logger = logging.getLogger(self.__class__.__name__)

    # ------------------------------------------------------------------
    # Public keyword
    # ------------------------------------------------------------------

    @keyword("Validate JSON Schema")
    def validate_json_schema(self, data: dict[str, Any] | str, schema: dict[str, Any] | str, step_title: str, ignore_fields: list[str] | str | None = None) -> None:
        """
        ***| Description |***
        - Validate JSON data against a JSON schema and generate HTML report with tree view
        - Always uses strict_mode=True: Raises exception immediately on first validation error

        ***| Parameters |***
        - **data**: Dictionary or JSON string to validate
        - **schema**: JSON schema as dict, or file path to schema JSON file
        - **step_title**: Title for HTML report step
        - **ignore_fields**: List of field paths to ignore during validation

        ***| Returns |***
        - None (raises exception if validation fails)

        ***| Example |***
        | Validate JSON Schema | ${response_data} | ${schema_dict} | Validate User Response | ignore_fields=['user.createdAt'] |
        | Validate JSON Schema | ${response_data} | /path/to/schema.json | Validate API Response |

        ***| Create By |***
        """
        if not JSONSCHEMA_AVAILABLE:
            raise ImportError(
                EM.SCHEMA_JSONSCHEMA_NOT_INSTALLED
            )

        start_time = time.time()

        # Parse data if it is a JSON string
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except json.JSONDecodeError as e:
                raise ValueError(EM.SCHEMA_INVALID_JSON_DATA.format(error=e))

        # Load schema from file if a path was given
        if isinstance(schema, str):
            if not os.path.exists(schema):
                raise FileNotFoundError(EM.SCHEMA_FILE_NOT_FOUND.format(path=schema))
            with open(schema, 'r', encoding='utf-8') as f:
                schema = json.load(f)

        if not isinstance(schema, dict):
            raise TypeError(EM.SCHEMA_MUST_BE_DICT)

        # Normalise ignore_fields
        ignore_fields = ignore_fields or []
        if isinstance(ignore_fields, str):
            ignore_fields = [ignore_fields]

        # Deep-copy data and strip ignored fields
        data_copy = json.loads(json.dumps(data))
        for field_path in ignore_fields:
            self._remove_field_by_path(data_copy, field_path)

        # Run validation (prefer CustomSchemaValidator when available)
        custom_errors = None
        if CUSTOM_VALIDATOR_AVAILABLE and not ignore_fields:
            try:
                custom_validator = _CustomSchemaValidator()
                custom_result = custom_validator.validate(data_copy, schema)
                custom_errors = custom_result.errors
            except Exception:
                custom_errors = None

        if custom_errors is None:
            validator = Draft7Validator(schema)
            errors = list(validator.iter_errors(data_copy))
        else:
            class _MockError:
                def __init__(self, err):
                    self.path = err.path.split('.') if err.path else []
                    self.absolute_path = self._convert_path(err.path)
                    self.message = err.message
                    self.validator = err.error_type

                def _convert_path(self, path_str):
                    if not path_str or path_str == 'root':
                        return []
                    parts = []
                    for p in path_str.replace('[', '.').replace(']', '').split('.'):
                        if p.isdigit():
                            parts.append(int(p))
                        elif p:
                            parts.append(p)
                    return parts

            errors = [_MockError(e) for e in custom_errors]

        end_time = time.time()
        validation_time = end_time - start_time
        validation_results = self._build_validation_results(
            schema, data_copy, errors, ignore_fields
        )
        schema_data = self._build_schema_data(
            schema=schema,
            validation_results=validation_results,
            errors=errors,
            ignore_fields=ignore_fields,
            validation_time=validation_time,
        )

        if errors:
            error_details = self._format_validation_errors(errors)
            html_description = self._create_schema_validation_html(
                schema=schema,
                data=data_copy,
                validation_results=validation_results,
                errors=errors,
                ignore_fields=ignore_fields,
                validation_time=validation_time,
                status="FAIL",
            )
            self._append_step(
                step_title=step_title,
                result="FAIL",
                description=html_description,
                schema_data=schema_data,
            )
            raise AssertionError(f"{EM.SCHEMA_VALIDATION_FAILED}:\n{error_details}")
        else:
            html_description = self._create_schema_validation_html(
                schema=schema,
                data=data_copy,
                validation_results=validation_results,
                errors=[],
                ignore_fields=ignore_fields,
                validation_time=validation_time,
                status="PASS",
            )
            self._append_step(
                step_title=step_title,
                result="PASS",
                description=html_description,
                schema_data=schema_data,
            )

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _append_step(
        self,
        step_title: str,
        result: str,
        description: str,
        schema_data: dict[str, Any] | None = None,
    ) -> None:
        """Delegate step logging to the callback if one was registered."""
        if self._step_log_callback is not None:
            self._step_log_callback(
                step_title=step_title,
                result=result,
                description=description,
                screenshot=False,
                attachment_path=None,
                description_is_html=True,
                step_type="schema",
                schema_data=schema_data,
            )

    def _build_schema_data(
        self,
        schema: dict[str, Any],
        validation_results: dict[str, Any],
        errors: list[Any],
        ignore_fields: list[str],
        validation_time: float,
    ) -> dict[str, Any]:
        """
        Build a structured flat list of schema fields for v2 template rendering.

        Returns a dict with:
            schema_fields  — list of {path, type, required, status, error}
            total          — int: total leaf fields counted
            valid          — int: fields with status 'pass'
            failed         — int: fields with status 'fail'
            extra          — int: fields with status 'extra'
            ignored        — int: fields with status 'ignored'
            schema_def_json — str: JSON-serialised schema
            validation_time — float: seconds taken
        """
        schema_fields: list[dict[str, Any]] = []
        self._flatten_validation_results(validation_results, schema_fields)

        total = len(schema_fields)
        valid = sum(1 for f in schema_fields if f["status"] == "pass")
        failed = sum(1 for f in schema_fields if f["status"] == "fail")
        extra = sum(1 for f in schema_fields if f["status"] == "extra")
        ignored = sum(1 for f in schema_fields if f["status"] == "ignored")

        try:
            schema_def_json = json.dumps(schema, indent=2, ensure_ascii=False)
        except Exception:
            schema_def_json = "{}"

        return {
            "schema_fields": schema_fields,
            "total": total,
            "valid": valid,
            "failed": failed,
            "extra": extra,
            "ignored": ignored,
            "schema_def_json": schema_def_json,
            "validation_time": round(validation_time, 4),
        }

    def _flatten_validation_results(
        self,
        node: dict[str, Any],
        out: list[dict[str, Any]],
    ) -> None:
        """
        Recursively walk the validation_results tree and collect leaf nodes.

        Each leaf becomes one row in `schema_fields`:
            path     — dot-notation field path (str)
            type     — expected JSON Schema type string (str | None)
            required — bool
            status   — 'pass' | 'fail' | 'extra' | 'ignored'
            error    — first error message string, or None
        """
        children = node.get("children", {})
        if not children:
            path = node.get("path")
            if path is None:
                return
            fs = node.get("schema", {})
            ft = fs.get("type")
            if isinstance(ft, list):
                ft = "/".join(ft)
            error_msg = node["errors"][0] if node.get("errors") else None
            out.append({
                "path": path,
                "type": ft,
                "required": bool(node.get("is_required")),
                "status": node.get("status", "pass"),
                "error": error_msg,
            })
            return

        for child in children.values():
            self._flatten_validation_results(child, out)

    def _remove_field_by_path(self, data: dict[str, Any], field_path: str) -> None:
        """Remove a field from nested dictionary using dot notation path."""
        parts = field_path.split('.')
        current = data
        for part in parts[:-1]:
            if isinstance(current, dict) and part in current:
                current = current[part]
            else:
                return
        if isinstance(current, dict) and parts[-1] in current:
            del current[parts[-1]]

    def _build_validation_results(self, schema: dict[str, Any], data: Any, errors: list[Any], ignore_fields: list[str]) -> dict[str, Any]:
        """Build a tree structure showing validation results for each field."""
        results = {
            'type': 'root',
            'status': 'pass' if not errors else 'fail',
            'children': {},
        }

        if schema.get('type') == 'array' and 'items' in schema:
            if isinstance(data, list):
                max_items = 100
                for idx, item_data in enumerate(data[:max_items]):
                    results['children'][f"[{idx}]"] = self._build_field_result(
                        str(idx), schema['items'], item_data, errors, ignore_fields
                    )
                if len(data) > max_items:
                    results['children'][f"... +{len(data) - max_items} more items"] = {
                        'path': 'truncated',
                        'schema': {},
                        'data': f'({len(data) - max_items} items hidden)',
                        'status': 'info',
                        'is_required': False,
                        'is_extra': False,
                        'errors': [],
                        'children': {},
                    }
        elif 'properties' in schema:
            required_fields = schema.get('required', [])
            for prop_name, prop_schema in schema['properties'].items():
                data_value = data.get(prop_name) if isinstance(data, dict) else None
                results['children'][prop_name] = self._build_field_result(
                    prop_name, prop_schema, data_value, errors, ignore_fields,
                    is_required=prop_name in required_fields,
                )
            if isinstance(data, dict):
                for extra_key in sorted(
                    set(data.keys()) - set(schema.get('properties', {}).keys())
                ):
                    results['children'][extra_key] = {
                        'path': extra_key,
                        'schema': {},
                        'data': data[extra_key],
                        'status': 'extra',
                        'is_required': False,
                        'is_extra': True,
                        'errors': [f"Unexpected field: '{extra_key}'"],
                        'children': {},
                    }
        else:
            results['children']['value'] = self._build_field_result(
                '', schema, data, errors, ignore_fields
            )

        return results

    def _build_field_result(
        self, field_path: str, field_schema: dict[str, Any], field_data: Any, errors: list[Any], ignore_fields: list[str],
        depth: int = 0, is_required: bool = False
    ) -> dict[str, Any]:
        """Recursively build validation result for a field."""
        is_ignored = field_path in ignore_fields
        field_errors = [
            e for e in errors if self._error_matches_path_exact(e, field_path)
        ]

        if is_ignored:
            status = 'ignored'
        elif field_errors:
            status = 'fail'
        elif field_data is None and is_required:
            status = 'fail'
        else:
            status = 'pass'

        result = {
            'path': field_path,
            'schema': field_schema,
            'data': field_data,
            'status': status,
            'is_required': is_required,
            'errors': [e.message for e in field_errors] if field_errors else [],
            'children': {},
        }

        if isinstance(field_schema, dict) and field_schema.get('type') == 'array' and 'items' in field_schema:
            if isinstance(field_data, list):
                for idx, item_data in enumerate(field_data):
                    child_path = (
                        f"{field_path}[{idx}]" if field_path else f"[{idx}]"
                    )
                    item_result = self._build_field_result(
                        child_path, field_schema['items'], item_data,
                        errors, ignore_fields, depth + 1,
                    )
                    if (
                        isinstance(item_data, dict)
                        and isinstance(field_schema['items'], dict)
                        and 'properties' in field_schema['items']
                    ):
                        for extra_key in sorted(
                            set(item_data.keys())
                            - set(field_schema['items'].get('properties', {}).keys())
                        ):
                            item_result['children'][extra_key] = {
                                'path': f"{child_path}.{extra_key}",
                                'schema': {},
                                'data': item_data[extra_key],
                                'status': 'extra',
                                'is_required': False,
                                'is_extra': True,
                                'errors': [f"Unexpected field: '{extra_key}'"],
                                'children': {},
                            }
                    result['children'][f"[{idx}]"] = item_result

        elif isinstance(field_schema, dict) and 'properties' in field_schema:
            required_fields = field_schema.get('required', [])
            for prop_name, prop_schema in field_schema['properties'].items():
                child_path = (
                    f"{field_path}.{prop_name}" if field_path else prop_name
                )
                child_data = (
                    field_data.get(prop_name) if isinstance(field_data, dict) else None
                )
                result['children'][prop_name] = self._build_field_result(
                    child_path, prop_schema, child_data,
                    errors, ignore_fields, depth + 1,
                    is_required=prop_name in required_fields,
                )
            if isinstance(field_data, dict):
                for extra_key in sorted(
                    set(field_data.keys())
                    - set(field_schema.get('properties', {}).keys())
                ):
                    child_path = (
                        f"{field_path}.{extra_key}" if field_path else extra_key
                    )
                    result['children'][extra_key] = {
                        'path': child_path,
                        'schema': {},
                        'data': field_data[extra_key],
                        'status': 'extra',
                        'is_required': False,
                        'is_extra': True,
                        'errors': [f"Unexpected field: '{extra_key}'"],
                        'children': {},
                    }

        if result['children'] and any(
            c.get('status') in ('fail', 'extra')
            for c in result['children'].values()
            if isinstance(c, dict)
        ):
            if result['status'] == 'pass':
                result['status'] = 'fail'

        return result

    def _error_matches_path_exact(self, error: Any, field_path: str) -> bool:
        """Check if a validation error matches exactly this field path."""
        error_path = (
            '.'.join([str(p) for p in error.path]) if error.path else ''
        )
        if error_path.startswith('root.'):
            error_path = error_path[5:]
        elif error_path.startswith('root['):
            error_path = error_path[4:]
        elif error_path == 'root':
            error_path = ''
        error_path = re.sub(r'\[(\d+)\]', r'.\1', error_path).lstrip('.')
        field_path_normalized = (
            re.sub(r'\[(\d+)\]', r'.\1', field_path).lstrip('.')
        )
        return error_path == field_path_normalized

    def _format_validation_errors(self, errors: list[Any]) -> str:
        """Format validation errors into a readable multi-line string."""
        if not errors:
            return ""
        error_groups = defaultdict(list)
        for error in errors:
            path = (
                '.'.join([str(p) for p in error.path]) if error.path else 'root'
            )
            error_groups[error.message].append(path)
        error_lines = []
        for error_msg, paths in error_groups.items():
            if len(paths) == 1:
                error_lines.append(f"  • {paths[0]}: {error_msg}")
            else:
                error_lines.append(f"  • [{len(paths)} occurrences] {error_msg}")
                for path in paths[:5]:
                    error_lines.append(f"    - {path}")
                if len(paths) > 5:
                    error_lines.append(f"    ... and {len(paths) - 5} more")
            if len(error_lines) >= 20:
                break
        return '\n'.join(error_lines)

    def _create_schema_validation_html(
        self, schema: dict[str, Any], data: Any, validation_results: dict[str, Any], errors: list[Any],
        ignore_fields: list[str], validation_time: float, status: str
    ) -> str:
        """Create HTML visualization of schema validation results."""
        total_fields = self._count_total_fields(validation_results)
        passed_fields = self._count_fields_by_status(validation_results, 'pass')
        failed_fields = self._count_fields_by_status(validation_results, 'fail')
        extra_fields_count = self._count_fields_by_status(validation_results, 'extra')
        tree_html = self._build_tree_html(validation_results)

        error_html = ""
        if errors:
            items = []
            for e in errors[:100]:
                path = (
                    '.'.join([str(p) for p in e.path]) if e.path else 'root'
                )
                items.append(
                    f'<div class="sv-e">'
                    f'<span class="sv-e-path">{escape_html(path)}</span>'
                    f'<span class="sv-e-msg">{escape_html(e.message)}</span>'
                    f'</div>'
                )
            if len(errors) > 100:
                items.append(
                    f'<div class="sv-e warn">'
                    f'⚠️ {len(errors) - 100} more errors hidden'
                    f'</div>'
                )
            error_html = (
                f'<div class="sv-errors">'
                f'<div class="sv-errors-hdr">Validation Errors ({len(errors)})</div>'
                f'{"".join(items)}'
                f'</div>'
            )

        ignore_html = ""
        if ignore_fields:
            codes = " ".join(
                f'<code class="sv-ign-field">{escape_html(f)}</code>'
                for f in ignore_fields
            )
            ignore_html = (
                f'<div class="sv-ignore">'
                f'<span class="sv-ignore-lbl">Ignored ({len(ignore_fields)}):</span> {codes}'
                f'</div>'
            )

        return (
            f'<div class="sv-wrap">'
            f'<div class="sv-sum">'
            f'<span class="sv-p">Schema validation {status.lower()} in {validation_time:.4f}s</span>'
            f'<span class="sv-bar">'
            f'<span class="sv-cnt pass">✓ {passed_fields}</span>'
            f'<span class="sv-cnt fail">✗ {failed_fields}</span>'
            + (f'<span class="sv-cnt extra">★ {extra_fields_count}</span>' if extra_fields_count > 0 else '')
            + (f'<span class="sv-cnt ign">⊘ {len(ignore_fields)}</span>' if ignore_fields else '')
            + f'<span class="sv-cnt total">/ {total_fields} total</span>'
            f'</span>'
            f'</div>'
            f'{error_html}'
            f'{ignore_html}'
            f'<div class="sv-tbl-wrap">'
            f'<div class="sv-tree">'
            + (tree_html if tree_html else '<p class="sv-empty">No fields to display</p>')
            + '</div></div></div>'
        )

    def _count_total_fields(self, results: dict[str, Any], count: int = 0) -> int:
        """Count total leaf fields."""
        if not ('children' in results and results['children']):
            return (
                count + 1
                if 'path' in results and results.get('path') is not None
                else count
            )
        for child in results['children'].values():
            count = self._count_total_fields(child, count)
        return count

    def _count_fields_by_status(self, results: dict[str, Any], target_status: str, count: int = 0) -> int:
        """Count leaf fields by status."""
        if not ('children' in results and results['children']):
            if (
                'status' in results
                and results.get('path') is not None
                and results['status'] == target_status
            ):
                return count + 1
            return count
        for child in results['children'].values():
            count = self._count_fields_by_status(child, target_status, count)
        return count

    def _build_tree_html(self, results: dict[str, Any], depth: int = 0) -> str:
        """Build HTML tree visualization."""
        if 'children' not in results or not results['children']:
            return ""

        html_parts = []
        children_items = list(results['children'].items())
        if depth == 0 and len(children_items) > 100:
            html_parts.append(
                f'<div style="padding:8px;background:#fff3cd;border-left:4px solid '
                f'#ffc107;color:#856404;margin:8px 0">'
                f'<strong>⚠️ Showing first 100 of {len(children_items)} items'
                f'</strong></div>'
            )
            children_items = children_items[:100]

        icons = {
            'pass':    '<span style="color:#28a745">✓</span>',
            'fail':    '<span style="color:#dc3545">✗</span>',
            'ignored': '<span style="color:#ffc107">⊘</span>',
            'extra':   '<span style="color:#6610f2">★</span>',
        }

        for field_name, fr in children_items:
            status = fr.get('status', 'info')
            icon = icons.get(status, '<span style="color:#17a2b8">•</span>')

            fs = fr.get('schema', {})
            ft = fs.get('type', 'any')
            if isinstance(ft, list):
                ft = '/'.join(ft)

            has_ch = bool(fr.get('children'))
            is_cont = has_ch and ft in ['object', 'array']

            # Mandatory / Optional / Extra badge
            badge = ''
            if not is_cont:
                if fr.get('is_extra'):
                    badge = '<span class="sv-badge sv-extra">Extra</span>'
                elif fr.get('is_required'):
                    badge = '<span class="sv-badge sv-req">Mandatory</span>'
                else:
                    badge = '<span class="sv-badge sv-opt">Optional</span>'

            # Enum badge
            enum_b = ''
            if not is_cont and 'enum' in fs:
                ev = fs['enum']
                ed = ', '.join([escape_html(str(v)) for v in ev[:3]])
                if len(ev) > 3:
                    ed += f', ... (+{len(ev) - 3})'
                enum_b = f'<span class="sv-badge sv-enum">Enum: [{ed}]</span>'

            # Expected type badge
            exp_b = ''
            if not is_cont:
                ep = []
                if ft and ft != 'any':
                    ep.append(ft)
                if 'format' in fs:
                    ep.append(f"format: {fs['format']}")
                if ep:
                    exp_b = (
                        f'<span class="sv-badge sv-exp">'
                        f'[Expected: {escape_html(", ".join(ep))}]</span>'
                    )

            # Actual type badge
            fd = fr.get('data')
            at_b = ''
            if not is_cont and fd is not None:
                at_b = (
                    f'<span class="sv-badge sv-actual">'
                    f'[Actual: {get_python_type_name(fd)}]</span>'
                )

            # Actual value display
            if fd is not None:
                if isinstance(fd, dict):
                    vd = (
                        f'<span class="sv-val">'
                        f'<span class="sv-lbl">Actual:</span> '
                        f'{{...}} ({len(fd)} keys)</span>'
                    )
                elif isinstance(fd, list):
                    vd = (
                        f'<span class="sv-val">'
                        f'<span class="sv-lbl">Actual:</span> '
                        f'[...] ({len(fd)} items)</span>'
                    )
                else:
                    vd = (
                        f'<span class="sv-val">'
                        f'<span class="sv-lbl">Actual:</span> '
                        f'{escape_html(str(fd))}</span>'
                    )
            else:
                vd = (
                    '<span class="sv-val">'
                    '<span class="sv-lbl">Actual:</span> '
                    '<span class="sv-null">null</span></span>'
                )

            nc = 'sv-node' + (
                ' sv-fail' if status == 'fail'
                else ' sv-extra' if status == 'extra'
                else ''
            )
            tc = (
                f"sv-type-{ft.split('/')[0].strip().lower()}" if ft else "sv-type-any"
            )

            n = (
                f'<div class="{nc}">'
                f'<div>{icon} <span class="sv-fname">{escape_html(field_name)}</span>'
                f' <span class="sv-ftype {tc}">{escape_html(ft)}</span>'
                f' {badge} {enum_b} {exp_b} {at_b} {vd}</div>'
            )
            if fr.get('errors'):
                for err in fr['errors']:
                    n += f'<span class="sv-err">Error: {escape_html(err)}</span>'
            if fr.get('children'):
                n += self._build_tree_html(fr, depth + 1)
            n += '</div>'
            html_parts.append(n)

        return ''.join(html_parts)
