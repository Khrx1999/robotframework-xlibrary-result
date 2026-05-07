# -*- coding: utf-8 -*-
"""
filters.py
----------
Jinja2 template filters and global helpers for HTML report rendering.

Provides color/badge mapping functions and rendering helpers for the
v2 CSS-variable design system (shadcn/ui inspired, self-contained, dark-mode).
"""

from __future__ import annotations

import json
import re
import shlex
from threading import Lock
from xml.dom import minidom

from markupsafe import Markup

from .utils.formatters import escape_html

__all__ = [
    "BADGE_MAP",
    "BORDER_COLOR_MAP",
    "badge_map",
    "border_map",
    "pass_rate_color",
    "format_data_for_html",
    "render_json_viewer",
    "format_json_viewer",
    "render_root_cause_badge",
    "render_curl_command",
    "render_duration_bar",
    "render_diff_viewer",
    "render_list_diff_viewer",
    "DIFF_VIEWER_INLINE_CSS",
]

# ---------------------------------------------------------------------------
# Constants — CSS variable / shorthand classes (v2 design system)
# ---------------------------------------------------------------------------

#: Maps result status to dict with ``class`` (and optional ``style``) keys.
BADGE_MAP: dict[str, dict[str, str]] = {
    "PASS":     {"class": "s-badge pass"},
    "FAIL":     {"class": "s-badge fail"},
    "INFO":     {"class": "s-badge", "style": "background:var(--info-bg);color:var(--info-text)"},
    "WARNING":  {"class": "s-badge warn"},
    "WARN":     {"class": "s-badge warn"},
    "SKIP":     {"class": "s-badge", "style": "background:var(--skip-bg);color:var(--skip-text)"},
    "SETUP":    {"class": "s-badge", "style": "background:#ede9fe;color:#5b21b6"},
    "TEARDOWN": {"class": "s-badge", "style": "background:#ede9fe;color:#5b21b6"},
}

#: Maps result status to shorthand left-border CSS class (.scard.bp etc.)
BORDER_COLOR_MAP: dict[str, str] = {
    "PASS":     "bp",
    "FAIL":     "bf",
    "INFO":     "bi",
    "WARNING":  "bw",
    "WARN":     "bw",
    "SKIP":     "bsk",
    "SETUP":    "bst",
    "TEARDOWN": "bst",
}

# ---------------------------------------------------------------------------
# Unique counter for JSON viewer element IDs (thread-safe)
# ---------------------------------------------------------------------------

_jv_counter = 0
_jv_lock = Lock()


def _next_jv_id() -> str:
    global _jv_counter
    with _jv_lock:
        _jv_counter += 1
        return f"jv-{_jv_counter}"


# ---------------------------------------------------------------------------
# Template globals (callable from Jinja2 expressions)
# ---------------------------------------------------------------------------

def badge_map(result_upper: str) -> dict[str, str]:
    """Return badge CSS data for a test result status.

    Args:
        result_upper: Status string in upper-case
            (``"PASS"``, ``"FAIL"``, ``"INFO"``, ``"WARNING"``, …).

    Returns:
        dict: ``{"class": "<css-class>"}`` with optional ``"style"`` key.
              Falls back to neutral gray for unknown statuses.
    """
    return BADGE_MAP.get(
        result_upper,
        {"class": "s-badge", "style": "background:var(--muted);color:var(--muted-fg)"},
    )


def border_map(result_upper: str) -> str:
    """Return the left-border shorthand CSS class for a test result status.

    Args:
        result_upper: Status string in upper-case.

    Returns:
        str: Shorthand class, e.g. ``"bp"`` (pass), ``"bf"`` (fail).
             Falls back to ``"bi"`` (info/neutral) for unknown statuses.
    """
    return BORDER_COLOR_MAP.get(result_upper, "bi")


def pass_rate_color(rate: float) -> str:
    """Return a CSS variable colour class based on a pass-rate percentage.

    Args:
        rate: Pass rate as a number between 0 and 100.

    Returns:
        str: ``"clr-pass"`` for >= 80, ``"clr-warn"`` for >= 50,
             ``"clr-fail"`` otherwise.
    """
    if rate >= 80:
        return "clr-pass"
    if rate >= 50:
        return "clr-warn"
    return "clr-fail"


# ---------------------------------------------------------------------------
# JSON Viewer helper
# ---------------------------------------------------------------------------

def render_json_viewer(data, title: str = "", expanded: str = "1") -> Markup:
    """Render JSON data as an interactive viewer container for the v2 design.

    Produces a ``<div class="jv" id="jv-N">`` block initialised by
    ``app.js`` via ``rJV(id, data, title, expanded)`` on DOMContentLoaded.

    Args:
        data: dict, list, or JSON string.
        title: Optional title shown in the viewer header bar.
        expanded: Initial expansion — ``"true"``/``"false"`` or numeric string
            like ``"1"`` or ``"2"``.

    Returns:
        Markup: Safe HTML string with the viewer container.
    """
    if isinstance(data, (dict, list)):
        json_str = json.dumps(data, indent=2, ensure_ascii=False)
    elif isinstance(data, str):
        try:
            json.loads(data)
            json_str = data
        except (json.JSONDecodeError, ValueError):
            json_str = json.dumps(data)  # wrap plain string as JSON string value
    else:
        json_str = json.dumps(data)

    escaped_title = escape_html(title) if title else ""
    jv_id = _next_jv_id()

    return Markup(
        f'<div class="jv" id="{jv_id}"'
        f' data-title="{escaped_title}"'
        f' data-expanded="{expanded}">'
        f'<script type="application/json">{json_str}</script>'
        f'</div>'
    )


# ---------------------------------------------------------------------------
# New v2 render helpers
# ---------------------------------------------------------------------------

def render_root_cause_badge(status_code: int | str | None, error_message: str | None) -> Markup:
    """Return an HTML root-cause badge for a failed step.

    Heuristically classifies the failure based on HTTP status and error text.

    Returns:
        Markup: ``<span class="rc-badge ...">label</span>`` or empty string.
    """
    label = None
    css_class = "rc-badge"

    code = int(status_code) if str(status_code or "").isdigit() else 0

    if code >= 500:
        label, css_class = "SERVER ERR", "rc-badge rc-server"
    elif code in (401, 403):
        label, css_class = "AUTH ERROR", "rc-badge rc-auth"
    elif error_message:
        msg_lower = str(error_message).lower()
        if "timeout" in msg_lower:
            label, css_class = "TIMEOUT", "rc-badge rc-timeout"
        elif "mismatch" in msg_lower or "expected" in msg_lower or "validation failed" in msg_lower:
            label, css_class = "MISMATCH", "rc-badge rc-mismatch"

    if not label:
        return Markup("")

    return Markup(f'<span class="{css_class}">{escape_html(label)}</span>')


def render_curl_command(
    method: str,
    url: str,
    headers: dict | str | None = None,
    body: dict | str | None = None,
) -> str:
    """Generate a cURL command string from request components.

    Args:
        method: HTTP method (GET, POST, …).
        url: Request URL.
        headers: Dict or JSON string of request headers.
        body: Dict or JSON string of request body.

    Returns:
        str: cURL command (not HTML-escaped — use ``escape_html`` in templates).
    """
    method = (method or "GET").upper()
    parts = [f"curl -X {method}", shlex.quote(url)]

    # Parse headers
    if headers:
        if isinstance(headers, str):
            try:
                headers = json.loads(headers)
            except Exception:
                headers = {}
        if isinstance(headers, dict):
            for k, v in headers.items():
                parts.append(f"-H {shlex.quote(f'{k}: {v}')}")

    # Parse body
    if body and method not in ("GET", "HEAD"):
        if isinstance(body, (dict, list)):
            body_str = json.dumps(body, ensure_ascii=False)
        elif isinstance(body, str):
            body_str = body
        else:
            body_str = str(body)
        if body_str.strip() and body_str.strip() != "{}":
            parts.append(f"-d {shlex.quote(body_str)}")

    return " \\\n  ".join(parts)


def render_duration_bar(duration: float, max_duration: float, max_px: int = 60) -> Markup:
    """Return an HTML mini duration bar proportional to max_duration.

    Args:
        duration:     This step's duration in seconds.
        max_duration: The slowest step's duration in the same test case.
        max_px:       Maximum bar width in pixels (default 60).

    Returns:
        Markup: ``<span class="dur-bar" style="width:{N}px"></span>``.
    """
    if max_duration and max_duration > 0:
        width = int((duration / max_duration) * max_px)
    else:
        width = 0
    width = max(0, min(width, max_px))
    return Markup(f'<span class="dur-bar" style="width:{width}px"></span>')


_diff_counter = 0
# Lock to make _diff_counter increment thread-safe under Pabot parallel execution.
# Without this, two parallel renders could share the same dw_id and toggle each other.
_diff_counter_lock = Lock()


def render_diff_viewer(diff_data: dict) -> Markup:
    """Render a 3-mode diff viewer (Table / JSON / Inline) from a diff_data dict.

    Args:
        diff_data: Dict produced by ``DataComparator._build_diff_data`` with keys:
            ``diff_rows``, ``matched_count``, ``mismatched_count``, ``ignored_count``,
            ``expected_json``, ``actual_json``, ``expected_label``, ``actual_label``,
            ``error_message``.

    Returns:
        Markup: Self-contained HTML diff viewer (matches Demo design system).
    """
    global _diff_counter
    if not diff_data:
        return Markup("")

    with _diff_counter_lock:
        _diff_counter += 1
        dw_id = f"dw-{_diff_counter}"

    diff_rows = diff_data.get("diff_rows", [])
    matched = diff_data.get("matched_count", 0)
    mismatched = diff_data.get("mismatched_count", 0)
    ignored = diff_data.get("ignored_count", 0)
    expected_label = escape_html(diff_data.get("expected_label", "Expected"))
    actual_label = escape_html(diff_data.get("actual_label", "Actual"))
    expected_json = diff_data.get("expected_json", "{}")
    actual_json = diff_data.get("actual_json", "{}")

    # Summary
    match_sym = "&#10003; " if mismatched == 0 else ""
    summary_html = (
        f'<div class="diff-sum" style="margin:0;flex:1">'
        f'<span class="dc m">{match_sym}{matched} matched</span>'
        f'<span class="dc x">{mismatched} mismatched</span>'
        + (f'<span class="dc ig">{ignored} ignored</span>' if ignored else "")
        + f'</div>'
    )

    # Mode toggle buttons
    mode_buttons = (
        f'<div class="diff-mode">'
        f'<button class="active" onclick="togDiffView(this,\'{dw_id}\',\'table\')">Table</button>'
        f'<button onclick="togDiffView(this,\'{dw_id}\',\'json\')">JSON</button>'
        f'<button onclick="togDiffView(this,\'{dw_id}\',\'inline\')">Inline</button>'
        f'</div>'
    )

    # Map verbose status → CSS suffix
    _status_css = {"match": "match", "mismatch": "mis", "ignored": "ign", "extra": "extra"}

    # Side-by-side grid rows
    def _row(row: dict, use_expected: bool) -> str:
        status_raw = row.get("status", "match")
        status_css = _status_css.get(status_raw, status_raw)
        key = escape_html(str(row.get("key", "")))
        val = _format_value(row.get("expected") if use_expected else row.get("actual"))
        val_esc = escape_html(val)
        val_cls = "ok" if status_css == "match" else ("bad" if status_css == "mis" else "")
        val_html = f'<span class="dv{" " + val_cls if val_cls else ""}">{val_esc}</span>'
        type_diff = row.get("type_diff")
        type_badge = (
            f'<span class="type-badge">{escape_html(type_diff)}</span>'
            if type_diff and not use_expected else ""
        )
        return (
            f'<div class="dr {status_css}">'
            f'<span class="dk">&quot;{key}&quot;</span>: {val_html}{type_badge}'
            f'</div>'
        )

    exp_rows = "".join(_row(r, True) for r in diff_rows)
    act_rows = "".join(_row(r, False) for r in diff_rows)

    diff_grid = (
        f'<div class="diff-grid">'
        f'<div class="diff-p"><div class="diff-ph"><span>{expected_label}</span></div>{exp_rows}</div>'
        f'<div class="diff-p"><div class="diff-ph"><span>{actual_label}</span></div>{act_rows}</div>'
        f'</div>'
    )

    # JSON viewer grid (hidden by default)
    exp_viewer = render_json_viewer(expected_json, title=str(diff_data.get("expected_label", "Expected")))
    act_viewer = render_json_viewer(actual_json, title=str(diff_data.get("actual_label", "Actual")))
    diff_jv_grid = (
        f'<div class="diff-jv-grid">'
        f'<div><p class="diff-jv-title">{expected_label}</p>{exp_viewer}</div>'
        f'<div><p class="diff-jv-title">{actual_label}</p>{act_viewer}</div>'
        f'</div>'
    )

    # Inline view (hidden by default)
    inline_rows = ""
    for row in diff_rows:
        status = row.get("status", "match")
        status_css = _status_css.get(status, status)
        key = escape_html(str(row.get("key", "")))
        exp_val = escape_html(_format_value(row.get("expected")))
        act_val = escape_html(_format_value(row.get("actual")))
        if status == "match":
            inline_rows += (
                f'<div class="dr match">'
                f'<span class="dk">&quot;{key}&quot;</span>: <span class="dv ok">{act_val}</span>'
                f'</div>'
            )
        elif status in ("mismatch", "mis"):
            inline_rows += (
                f'<div class="dr mis">'
                f'<span class="dk">&quot;{key}&quot;</span>: '
                f'<span class="old-val">{exp_val}</span>'
                f'<span class="chg-sep">&#8594;</span>'
                f'<span class="new-val">{act_val}</span>'
                f'</div>'
            )
        else:
            inline_rows += (
                f'<div class="dr ign">'
                f'<span class="dk">&quot;{key}&quot;</span>: <span class="dv">{act_val}</span>'
                f'</div>'
            )
    diff_inline = f'<div class="diff-inline">{inline_rows}</div>'

    return Markup(
        f'<div class="diff-wrap" id="{dw_id}">'
        f'<div class="diff-ctrl">{summary_html}{mode_buttons}</div>'
        f'{diff_grid}'
        f'{diff_jv_grid}'
        f'{diff_inline}'
        f'</div>'
    )


def _format_value(val) -> str:
    """Return a concise string representation of a value for diff display."""
    if val is None:
        return "null"
    if isinstance(val, (dict, list)):
        try:
            s = json.dumps(val, ensure_ascii=False)
            return s[:120] + "…" if len(s) > 120 else s
        except Exception:
            return str(val)
    return str(val)


def render_list_diff_viewer(diff_data: dict) -> Markup:
    """Render a card-per-item diff viewer for list-of-dict comparisons.

    Each list item renders as a collapsible card showing field-level diff.
    Mismatched items are expanded by default; matched items are collapsed.

    Args:
        diff_data: Dict produced by ``DataComparator._build_diff_data`` with
            ``is_list_of_dicts=True``.  Each ``diff_rows`` entry may have a
            ``field_diff`` key (list of per-field comparison dicts).

    Returns:
        Markup: Self-contained HTML list diff viewer (Cards / JSON / Inline modes).
    """
    global _diff_counter
    if not diff_data:
        return Markup("")

    with _diff_counter_lock:
        _diff_counter += 1
        dw_id = f"dw-{_diff_counter}"

    diff_rows = diff_data.get("diff_rows", [])
    matched = diff_data.get("matched_count", 0)
    mismatched = diff_data.get("mismatched_count", 0)
    total = matched + mismatched
    expected_label = escape_html(diff_data.get("expected_label", "Expected"))
    actual_label = escape_html(diff_data.get("actual_label", "Actual"))
    expected_json = diff_data.get("expected_json", "[]")
    actual_json = diff_data.get("actual_json", "[]")

    match_sym = "&#10003; " if mismatched == 0 else ""
    summary_html = (
        f'<div class="li-sum">'
        f'<span style="color:var(--muted-foreground)">{total} items</span>'
        f'<span class="dc m">{match_sym}{matched} matched</span>'
        f'<span class="dc x">{mismatched} mismatched</span>'
        f'</div>'
    )

    mode_buttons = (
        f'<div class="diff-mode">'
        f'<button class="active" onclick="togListDiffView(this,\'{dw_id}\',\'cards\')">Cards</button>'
        f'<button onclick="togListDiffView(this,\'{dw_id}\',\'json\')">JSON</button>'
        f'<button onclick="togListDiffView(this,\'{dw_id}\',\'inline\')">Inline</button>'
        f'</div>'
    )

    _status_css = {"match": "match", "mismatch": "mis", "ignored": "ign", "extra": "extra"}
    all_match_expand = mismatched == 0 and total <= 5

    # Build one card per list item.
    # Use list + str.join (O(n)) instead of += concatenation (O(n²))
    # — critical for large diff lists (1000+ rows).
    cards_parts: list[str] = []
    for row in diff_rows:
        status = row.get("status", "match")
        status_css = _status_css.get(status, status)
        idx_key = escape_html(str(row.get("key", "")))
        field_diff = row.get("field_diff")
        is_expanded = status in ("mismatch", "mis", "extra") or all_match_expand

        # Build header preview from first 2-3 fields
        if field_diff:
            preview_parts = []
            for fd in field_diff[:3]:
                fk = str(fd.get("key", ""))
                fv = _format_value(fd.get("expected"))
                fv_short = fv[:30] + "…" if len(fv) > 30 else fv
                if isinstance(fd.get("expected"), str):
                    fv_short = f'"{fv_short}"'
                preview_parts.append(f"{fk}: {fv_short}")
            preview_text = escape_html(", ".join(preview_parts))
        else:
            raw = _format_value(row.get("expected"))
            preview_text = escape_html(raw[:60] + "…" if len(raw) > 60 else raw)

        status_label = "&#10007; mismatch" if status in ("mismatch", "mis", "extra") else ("&#10003; matched" if status == "match" else escape_html(status))
        chev_cls = "li-chev"
        hdr = (
            f'<div class="li-hdr" onclick="togListCard(this)">'
            f'<span class="li-idx">{idx_key}</span>'
            f'<span class="li-label">{preview_text}</span>'
            f'<span class="li-status">{status_label}</span>'
            f'<span class="{chev_cls}">&#9660;</span>'
            f'</div>'
        )

        body_display = ""
        if field_diff:
            exp_field_parts: list[str] = []
            act_field_parts: list[str] = []
            for fd in field_diff:
                fstatus = fd.get("status", "match")
                fstatus_css = _status_css.get(fstatus, fstatus)
                fkey = escape_html(str(fd.get("key", "")))
                fexp = escape_html(_format_value(fd.get("expected")))
                fact = escape_html(_format_value(fd.get("actual")))
                ftype_diff = fd.get("type_diff")
                ftype_badge = f'<span class="type-badge">{escape_html(ftype_diff)}</span>' if ftype_diff else ""
                val_cls_e = "ok" if fstatus_css == "match" else ("bad" if fstatus_css == "mis" else "")
                val_cls_a = val_cls_e
                exp_field_parts.append(
                    f'<div class="dr {fstatus_css}">'
                    f'<span class="dk">&quot;{fkey}&quot;</span>: '
                    f'<span class="dv{(" " + val_cls_e) if val_cls_e else ""}">{fexp}</span>'
                    f'</div>'
                )
                act_field_parts.append(
                    f'<div class="dr {fstatus_css}">'
                    f'<span class="dk">&quot;{fkey}&quot;</span>: '
                    f'<span class="dv{(" " + val_cls_a) if val_cls_a else ""}">{fact}</span>'
                    f'{ftype_badge}'
                    f'</div>'
                )
            exp_fields = "".join(exp_field_parts)
            act_fields = "".join(act_field_parts)
            body_inner = (
                f'<div class="diff-grid">'
                f'<div class="diff-p"><div class="diff-ph"><span>{expected_label}</span></div>{exp_fields}</div>'
                f'<div class="diff-p"><div class="diff-ph"><span>{actual_label}</span></div>{act_fields}</div>'
                f'</div>'
            )
        else:
            # Fallback: no field_diff (primitive list items)
            exp_str = escape_html(_format_value(row.get("expected")))
            act_str = escape_html(_format_value(row.get("actual")))
            val_cls = "ok" if status == "match" else "bad"
            body_inner = (
                f'<div class="li-raw">'
                f'<div><span class="li-col-hdr">{expected_label}</span>'
                f' <span class="dv {val_cls}">{exp_str}</span></div>'
                f'<div><span class="li-col-hdr">{actual_label}</span>'
                f' <span class="dv {val_cls}">{act_str}</span></div>'
                f'</div>'
            )

        card_cls = f"li-card {status_css}" + (" open" if is_expanded else "")
        cards_parts.append(
            f'<div class="{card_cls}">'
            f'{hdr}'
            f'<div class="li-body"{body_display}>{body_inner}</div>'
            f'</div>'
        )

    cards_view = f'<div class="li-cards">{"".join(cards_parts)}</div>'

    # JSON view (hidden by default)
    exp_viewer = render_json_viewer(expected_json, title=str(diff_data.get("expected_label", "Expected")))
    act_viewer = render_json_viewer(actual_json, title=str(diff_data.get("actual_label", "Actual")))
    diff_jv_grid = (
        f'<div class="diff-jv-grid" style="display:none">'
        f'<div><p class="diff-jv-title">{expected_label}</p>{exp_viewer}</div>'
        f'<div><p class="diff-jv-title">{actual_label}</p>{act_viewer}</div>'
        f'</div>'
    )

    # Inline view (hidden by default) — grouped by item, field-level nested.
    # Use list+join to avoid O(n²) string concatenation on large diff lists.
    inline_parts: list[str] = []
    for row in diff_rows:
        status = row.get("status", "match")
        status_css = _status_css.get(status, status)
        key = escape_html(str(row.get("key", "")))
        field_diff = row.get("field_diff")
        inline_parts.append(
            f'<div class="dr {status_css}" style="padding:0.3rem 0.75rem;font-weight:600;font-family:ui-monospace,monospace">'
            f'<span class="dk">{key}</span>'
            f'</div>'
        )
        if field_diff:
            for fd in field_diff:
                fstatus = fd.get("status", "match")
                fstatus_css = _status_css.get(fstatus, fstatus)
                fkey = escape_html(str(fd.get("key", "")))
                fexp = escape_html(_format_value(fd.get("expected")))
                fact = escape_html(_format_value(fd.get("actual")))
                if fstatus == "match":
                    inline_parts.append(
                        f'<div class="dr match" style="padding-left:1.5rem">'
                        f'<span class="dk">&quot;{fkey}&quot;</span>: <span class="dv ok">{fact}</span>'
                        f'</div>'
                    )
                else:
                    inline_parts.append(
                        f'<div class="dr mis" style="padding-left:1.5rem">'
                        f'<span class="dk">&quot;{fkey}&quot;</span>: '
                        f'<span class="old-val">{fexp}</span>'
                        f'<span class="chg-sep">&#8594;</span>'
                        f'<span class="new-val">{fact}</span>'
                        f'</div>'
                    )
        else:
            exp_val = escape_html(_format_value(row.get("expected")))
            act_val = escape_html(_format_value(row.get("actual")))
            if status == "match":
                inline_parts.append(
                    f'<div class="dr match" style="padding-left:1.5rem">'
                    f'<span class="dv ok">{act_val}</span>'
                    f'</div>'
                )
            else:
                inline_parts.append(
                    f'<div class="dr mis" style="padding-left:1.5rem">'
                    f'<span class="old-val">{exp_val}</span>'
                    f'<span class="chg-sep">&#8594;</span>'
                    f'<span class="new-val">{act_val}</span>'
                    f'</div>'
                )
    diff_inline = f'<div class="diff-inline">{"".join(inline_parts)}</div>'

    return Markup(
        f'<div class="li-wrap diff-wrap" id="{dw_id}">'
        f'<div class="diff-ctrl">{summary_html}{mode_buttons}</div>'
        f'{cards_view}'
        f'{diff_jv_grid}'
        f'{diff_inline}'
        f'</div>'
    )


# ---------------------------------------------------------------------------
# Inline CSS for log.html injection (no :root CSS variables available)
# ---------------------------------------------------------------------------

#: Minimal self-contained ``<style>`` block for injecting diff viewer HTML
#: into Robot Framework ``log.html``, which has no design-system CSS.
#: Uses hardcoded hex colors instead of CSS custom properties.
#: Prepend to any ``render_diff_viewer()`` or ``render_list_diff_viewer()``
#: output before calling ``robot.api.logger.info(css + html, html=True)``.
DIFF_VIEWER_INLINE_CSS: str = (
    "<style>"
    # Layout utilities
    ".diff-wrap{margin-top:.75rem}"
    ".diff-ctrl{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:.5rem;margin-bottom:.375rem}"
    # Summary bar
    ".diff-sum{padding:.625rem .875rem;margin-bottom:.5rem;background:#f4f4f5;border-radius:.5rem;font-size:.8125rem;display:flex;align-items:center;gap:.75rem;flex-wrap:wrap;font-family:-apple-system,sans-serif}"
    ".dc{display:inline-flex;align-items:center;gap:.25rem;font-weight:600;font-family:-apple-system,sans-serif}"
    ".dc.m{color:#10b981}.dc.x{color:#ef4444}.dc.e{color:#f59e0b}.dc.ig{color:#71717a}"
    # Mode toggle
    ".diff-mode{display:flex;border:1px solid #e4e4e7;border-radius:.375rem;overflow:hidden;flex-shrink:0}"
    ".diff-mode button{padding:.2rem .625rem;font-size:.7rem;font-weight:500;background:#fff;color:#71717a;cursor:pointer;border:none}"
    ".diff-mode button.active{background:#7c3aed;color:#fff}"
    # Side-by-side grid
    ".diff-grid{display:grid;grid-template-columns:1fr 1fr;gap:1rem;margin-top:1rem}"
    "@media(max-width:768px){.diff-grid{grid-template-columns:1fr}}"
    ".diff-p{background:#fff;border:1px solid #e4e4e7;border-radius:.5rem;overflow:hidden}"
    ".diff-ph{padding:.5rem .75rem;font-size:.75rem;font-weight:600;background:#f4f4f5;color:#71717a;border-bottom:1px solid #e4e4e7;display:flex;align-items:center;justify-content:space-between}"
    # Diff rows
    ".dr{padding:.25rem .75rem;font-size:.8125rem;font-family:ui-monospace,monospace}"
    ".dr.match{background:rgba(16,185,129,.08)}"
    ".dr.mis{background:rgba(239,68,68,.12)}"
    ".dr.extra{background:rgba(245,158,11,.08)}"
    ".dr.ign{opacity:.5;text-decoration:line-through}"
    ".dk{color:#7c3aed}"
    ".dv{color:#09090b}.dv.ok{color:#10b981}.dv.bad{color:#ef4444;font-weight:600}"
    ".type-badge{font-size:.7rem;background:#f59e0b;color:#fff;border-radius:3px;padding:0 4px;margin-left:4px}"
    # Hidden panels
    ".diff-jv-grid{display:none;grid-template-columns:1fr 1fr;gap:1rem;margin-top:.5rem}"
    ".diff-inline{border:1px solid #e4e4e7;border-radius:.5rem;overflow:hidden;display:none}"
    ".old-val{text-decoration:line-through;color:#71717a}"
    ".new-val{color:#ef4444;font-weight:600}"
    ".chg-sep{color:#71717a;margin:0 .125rem}"
    # List comparison cards
    ".li-wrap{display:flex;flex-direction:column;gap:.5rem;margin-top:.75rem}"
    ".li-sum{display:flex;align-items:center;gap:.75rem;padding:.625rem .875rem;background:#f4f4f5;border-radius:.5rem;font-size:.8125rem;flex-wrap:wrap;font-family:-apple-system,sans-serif}"
    ".li-card{border:1px solid #e4e4e7;border-radius:.5rem;overflow:hidden}"
    ".li-card.match{border-color:#6ee7b7}"
    ".li-card.mis{border-color:#fca5a5}"
    ".li-hdr{display:flex;align-items:center;gap:.625rem;padding:.45rem .75rem;background:#f4f4f5;cursor:pointer;user-select:none;font-family:-apple-system,sans-serif}"
    ".li-idx{font-family:ui-monospace,monospace;font-size:.7rem;font-weight:700;padding:.1rem .4rem;border-radius:.375rem;background:#e4e4e7;color:#18181b;flex-shrink:0}"
    ".li-label{font-size:.8125rem;font-weight:500;color:#09090b;flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}"
    ".li-status{display:inline-flex;align-items:center;gap:.25rem;font-size:.75rem;font-weight:600;margin-left:auto;flex-shrink:0}"
    ".li-status.match{color:#10b981}.li-status.mis{color:#ef4444}.li-status.extra{color:#f59e0b}.li-status.miss{color:#71717a}"
    ".li-chev{color:#71717a;flex-shrink:0}"
    ".li-body{display:none;padding:.75rem;border-top:1px solid #e4e4e7}"
    ".li-card.open .li-body{display:block}"
    "</style>"
)

# ---------------------------------------------------------------------------
# Template filters
# ---------------------------------------------------------------------------

def format_json_viewer(data, title: str = "", expanded: str = "1") -> Markup:
    """Jinja2 filter that wraps :func:`render_json_viewer`."""
    return render_json_viewer(data, title=title, expanded=expanded)


def format_data_for_html(data_str: str | None) -> Markup:
    """Convert a raw JSON or XML string into an interactive viewer or
    syntax-highlighted ``<pre>`` block.

    Detection order:

    1. **Empty** -- renders ``(Empty)``.
    2. **XML** (starts with ``<`` or ``<?xml``) -- pretty-printed XML in
       ``<pre><code class="language-xml">``.
    3. **JSON** -- rendered via :func:`render_json_viewer`.
    4. **Fallback** -- plain escaped ``<code>`` block.
    """
    if data_str is None:
        data_str = ""
    s = str(data_str).strip()

    if not s:
        return Markup(
            '<pre class="limited-json-request language-json" tabindex="0">'
            '<code class="language-json">(Empty)</code></pre>'
        )

    # Try XML
    if s.startswith("<") or re.match(r"^\s*<\?xml", s, re.IGNORECASE):
        try:
            parsed = minidom.parseString(s)
            pretty_xml = parsed.toprettyxml(indent="  ")
            return Markup(
                '<pre class="limited-json-request language-xml" tabindex="0">'
                f'<code class="language-xml">{escape_html(pretty_xml)}</code>'
                "</pre>"
            )
        except Exception:
            pass

    # Try JSON — use interactive viewer
    try:
        json.loads(s)
        return render_json_viewer(s)
    except Exception:
        pass

    # Fallback -- plain code
    return Markup(
        '<pre class="limited-json-request" tabindex="0">'
        f"<code>{escape_html(s)}</code>"
        "</pre>"
    )
