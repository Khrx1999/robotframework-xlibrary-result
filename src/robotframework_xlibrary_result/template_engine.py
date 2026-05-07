# -*- coding: utf-8 -*-
"""
template_engine.py
------------------
Template engine for HTML report generation using Jinja2.

Provides a :class:`TemplateEngine` that loads bundled templates from the
``xlibrary_result/templates/`` package directory, with optional user-override
support via a custom template directory (searched first).
"""

from __future__ import annotations

import json
import os
from typing import Any

from jinja2 import (
    ChoiceLoader,
    Environment,
    FileSystemLoader,
    select_autoescape,
)

from .filters import (
    BADGE_MAP,
    BORDER_COLOR_MAP,
    badge_map,
    border_map,
    format_data_for_html,
    format_json_viewer,
    pass_rate_color,
    render_root_cause_badge,
    render_curl_command,
    render_duration_bar,
    render_diff_viewer,
)

__all__ = ["TemplateEngine"]


class TemplateEngine:
    """Jinja2 template engine with package-bundled templates and user override support.

    Templates are loaded from ``xlibrary_result/templates/`` via
    :class:`jinja2.PackageLoader`.  When *custom_template_dir* is provided and
    the directory exists, a :class:`jinja2.FileSystemLoader` is prepended so
    that user templates take priority over the bundled ones.

    Args:
        custom_template_dir: Optional path to a directory containing override
            templates.  Only used when the path exists on disk.
    """

    def __init__(self, custom_template_dir: str | None = None):
        loaders = []
        if custom_template_dir and os.path.isdir(custom_template_dir):
            loaders.append(FileSystemLoader(custom_template_dir))
        # Load bundled templates from REPORT/templates/ (sibling directory)
        _bundled = os.path.join(os.path.dirname(__file__), "templates")
        loaders.append(FileSystemLoader(_bundled))

        # Jinja2 autoescape — ON for all templates (defense-in-depth XSS).
        # Templates that intentionally render trusted HTML (e.g. step.description
        # when description_is_html=True, prebuilt diff viewer Markup) MUST use
        # the `| safe` filter explicitly, OR return jinja2.Markup() from
        # Python helpers — both already wired up in filters.py.
        # Reverting to the previous "manual escape" mode would re-introduce
        # XSS via API response bodies / test data. DO NOT change.
        #
        # Note: we deliberately omit `default_for_string=True` because some
        # callers may render ad-hoc strings via Environment.from_string() and
        # expect raw HTML. File-loaded templates (the common case) still get
        # autoescape ON because their extensions match the html/xml defaults.
        self._env = Environment(
            loader=ChoiceLoader(loaders),
            autoescape=select_autoescape(default=True),
            trim_blocks=True,
            lstrip_blocks=True,
        )

        # Register globals (callable from templates)
        self._env.globals["badge_map"] = badge_map
        self._env.globals["border_map"] = border_map
        self._env.globals["pass_rate_color"] = pass_rate_color
        self._env.globals["BADGE_MAP"] = BADGE_MAP
        self._env.globals["BORDER_COLOR_MAP"] = BORDER_COLOR_MAP
        self._env.globals["render_root_cause_badge"] = render_root_cause_badge
        self._env.globals["render_curl_command"] = render_curl_command

        # Register filters
        self._env.filters["format_data"] = format_data_for_html
        self._env.filters["format_json_viewer"] = format_json_viewer
        self._env.filters["escape_html"] = self._escape_html_filter
        self._env.filters["from_json_safe"] = self._from_json_safe_filter
        self._env.filters["render_diff_viewer"] = render_diff_viewer
        self._env.filters["render_duration_bar"] = render_duration_bar

    @staticmethod
    def _from_json_safe_filter(value: Any, default: Any = None) -> Any:
        """Jinja2 filter that safely parses a JSON string into a Python object.

        Returns the parsed object on success, or *default* (empty dict by
        default) when parsing fails or the input is not a string.
        """
        if default is None:
            default = {}
        try:
            if isinstance(value, str):
                return json.loads(value)
            return value
        except (json.JSONDecodeError, TypeError):
            return default

    @staticmethod
    def _escape_html_filter(text: Any) -> str:
        """Jinja2 filter that HTML-escapes a value."""
        from .utils.formatters import escape_html

        return escape_html(str(text)) if text else ""

    def render(self, template_name: str, **context) -> str:
        """Render a named template with the given context variables.

        Args:
            template_name: Relative path to the template file inside the
                templates directory (e.g. ``"report.html"``).
            **context: Keyword arguments passed as template variables.

        Returns:
            str: The rendered template output.
        """
        tmpl = self._env.get_template(template_name)
        return tmpl.render(**context)

    def load_asset(self, filename: str) -> str:
        """Load a raw asset file (CSS / JS) from the ``templates/assets/`` directory.

        Args:
            filename: Name of the asset file, e.g. ``"style.css"`` or
                ``"main.js"``.

        Returns:
            str: The raw file contents as a string.
        """
        source, _, _ = self._env.loader.get_source(self._env, f"assets/{filename}")
        return source
