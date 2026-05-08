# -*- coding: utf-8 -*-
"""
Smoke tests — verify the package can be imported and instantiated cleanly
after ``pip install``. These tests intentionally do NOT exercise full
report generation (which needs Robot Framework runtime) — they prove the
import graph and the data layer are sound.

Run with:

    pytest tests/

Or directly:

    python -m pytest tests/test_smoke.py -v
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest


# ─────────────────────────────────────────────────────────────────────────────
# Top-level import surface
# ─────────────────────────────────────────────────────────────────────────────

def test_top_level_import():
    """The package can be imported and exposes its public API."""
    import robotframework_xlibrary_result as pkg

    assert hasattr(pkg, "__version__")
    assert isinstance(pkg.__version__, str)
    assert pkg.__version__.count(".") >= 2          # semver-ish

    # Public classes / dicts re-exported at package root
    assert hasattr(pkg, "XLibraryResult")
    assert hasattr(pkg, "DEFAULT_CONFIG")
    assert hasattr(pkg, "load_report_config")


def test_all_exports_resolvable():
    """Every name in __all__ should resolve to an actual attribute."""
    import robotframework_xlibrary_result as pkg

    for name in pkg.__all__:
        assert getattr(pkg, name, None) is not None, f"{name} listed in __all__ but missing"


# ─────────────────────────────────────────────────────────────────────────────
# Submodule structure (no `from modules.X import Y` style breakage)
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    "submodule",
    [
        "robotframework_xlibrary_result.errors",
        "robotframework_xlibrary_result.filters",
        "robotframework_xlibrary_result.template_engine",
        "robotframework_xlibrary_result.report_config_loader",
        "robotframework_xlibrary_result.config_loader",
        "robotframework_xlibrary_result.modules",
        "robotframework_xlibrary_result.modules.api_logger",
        "robotframework_xlibrary_result.modules.data_comparator",
        "robotframework_xlibrary_result.modules.html_generator",
        "robotframework_xlibrary_result.modules.image_processor",
        "robotframework_xlibrary_result.modules.schema_validator",
        "robotframework_xlibrary_result.modules.step_logger",
        "robotframework_xlibrary_result.modules.screenshot_enhancer",
        "robotframework_xlibrary_result.utils",
        "robotframework_xlibrary_result.utils.formatters",
        "robotframework_xlibrary_result.utils.serializers",
    ],
)
def test_submodule_importable(submodule):
    """Every submodule imports without error — proves relative imports work."""
    import importlib

    module = importlib.import_module(submodule)
    assert module is not None


# ─────────────────────────────────────────────────────────────────────────────
# Bundled defaults — the YAML must ship with the wheel
# ─────────────────────────────────────────────────────────────────────────────

def test_bundled_default_yaml_exists():
    """defaults/report.yaml is included in the installed package."""
    import robotframework_xlibrary_result as pkg

    pkg_dir = Path(pkg.__file__).parent
    yaml_path = pkg_dir / "defaults" / "report.yaml"
    assert yaml_path.exists(), f"Bundled default YAML missing: {yaml_path}"
    assert yaml_path.stat().st_size > 0


def test_load_report_config_falls_back_to_bundled(tmp_path):
    """Calling load_report_config from a directory with no report.yaml
    must succeed by falling back to the bundled default."""
    from robotframework_xlibrary_result import load_report_config

    config = load_report_config(str(tmp_path))
    assert isinstance(config, dict)
    assert "tool" in config
    assert "footer" in config
    assert "report" in config
    # tool.name comes from the bundled YAML — proves we found it
    assert config["tool"]["name"] == "XLibrary Result"


def test_default_config_has_expected_shape():
    """DEFAULT_CONFIG mirrors the bundled YAML structure."""
    from robotframework_xlibrary_result import DEFAULT_CONFIG

    for top_key in ("project", "tool", "footer", "report", "screenshot"):
        assert top_key in DEFAULT_CONFIG


# ─────────────────────────────────────────────────────────────────────────────
# Templates & assets — must be packaged for HTML generation to work
# ─────────────────────────────────────────────────────────────────────────────

def test_bundled_templates_packaged():
    """Critical Jinja templates ship inside the wheel."""
    import robotframework_xlibrary_result as pkg

    tpl_dir = Path(pkg.__file__).parent / "templates"
    assert tpl_dir.is_dir()
    assert (tpl_dir / "base.html").exists()
    assert (tpl_dir / "partials" / "footer.html").exists()
    assert (tpl_dir / "partials" / "header.html").exists()


def test_bundled_assets_packaged():
    """CSS / JS bundles ship inside the wheel."""
    import robotframework_xlibrary_result as pkg

    assets_dir = Path(pkg.__file__).parent / "templates" / "assets"
    assert assets_dir.is_dir()
    assert any(assets_dir.glob("*.css")), "no CSS files bundled"
    assert any(assets_dir.glob("*.js")), "no JS files bundled"


# ─────────────────────────────────────────────────────────────────────────────
# Pure-data utilities — exercised without Robot Framework runtime
# ─────────────────────────────────────────────────────────────────────────────

def test_safe_json_dumps_handles_decimal_and_datetime():
    """safe_json_dumps must serialise types stdlib json.dumps rejects."""
    from datetime import datetime
    from decimal import Decimal

    from robotframework_xlibrary_result.utils.serializers import safe_json_dumps

    payload = {
        "amount": Decimal("12.5"),
        "when": datetime(2026, 1, 1, 12, 0, 0),
    }
    out = safe_json_dumps(payload)
    parsed = json.loads(out)
    assert parsed["amount"] == 12.5
    assert parsed["when"].startswith("2026-01-01")


def test_convert_number_markers():
    """:number suffix should round-trip through real numeric types."""
    from robotframework_xlibrary_result.utils.serializers import convert_number_markers

    assert convert_number_markers("100:number") == 100
    assert convert_number_markers("3.14:number") == 3.14
    assert convert_number_markers({"a": "5:number"}) == {"a": 5}
    assert convert_number_markers(["1:number", "2.0:number"]) == [1, 2.0]


def test_escape_html_is_safe():
    from robotframework_xlibrary_result.utils.formatters import escape_html

    assert escape_html("<script>alert(1)</script>") == "&lt;script&gt;alert(1)&lt;/script&gt;"


# ─────────────────────────────────────────────────────────────────────────────
# Exception hierarchy
# ─────────────────────────────────────────────────────────────────────────────

def test_all_exceptions_inherit_base():
    """Every domain exception must inherit XLibraryResultError so callers
    can write a single catch-all clause."""
    from robotframework_xlibrary_result import (
        ApiLoggingError,
        ConfigurationError,
        DataComparisonError,
        FileOperationError,
        ImageComparisonError,
        ImageDecodeError,
        ReportGenerationError,
        SchemaValidationError,
        ScreenshotError,
        StepLoggingError,
        TemplateRenderError,
        XLibraryResultError,
    )

    for cls in (
        ImageDecodeError,
        ImageComparisonError,
        TemplateRenderError,
        ReportGenerationError,
        DataComparisonError,
        SchemaValidationError,
        StepLoggingError,
        ApiLoggingError,
        FileOperationError,
        ScreenshotError,
        ConfigurationError,
    ):
        assert issubclass(cls, XLibraryResultError), f"{cls.__name__} doesn't inherit base"


# ─────────────────────────────────────────────────────────────────────────────
# Class instantiation — proves Robot decorator imports don't break Python
# ─────────────────────────────────────────────────────────────────────────────

def test_xlibrary_result_instantiates():
    """Just creating the object should not require Robot runtime context."""
    from robotframework_xlibrary_result import XLibraryResult

    xr = XLibraryResult()
    assert xr is not None
    assert xr.steps == []
    # step_counter is implementation-defined; just assert it's a non-negative int
    assert isinstance(xr.step_counter, int)
    assert xr.step_counter >= 0


# ─────────────────────────────────────────────────────────────────────────────
# Template engine — exercise the escape_html filter path
# (regression test for the lazy-import fix at template_engine.py:118)
# ─────────────────────────────────────────────────────────────────────────────

def test_template_engine_escape_html_filter():
    """The Jinja2 ``escape_html`` filter triggers a lazy
    ``from .utils.formatters import escape_html`` import inside the filter
    body. The bare form ``from utils.formatters import escape_html`` would
    raise ``ModuleNotFoundError`` at filter-call time after ``pip install``
    — this regression test forces that import to execute.

    Note: Jinja2 autoescape is intentionally ON (defence-in-depth), so the
    output is double-escaped when the filter is applied to a non-Markup
    string. We don't care about the exact escaping — we only need to prove
    (a) the filter ran without ImportError and (b) raw HTML never reaches
    output.
    """
    from robotframework_xlibrary_result.template_engine import TemplateEngine

    engine = TemplateEngine()
    tmpl = engine._env.from_string("{{ value | escape_html }}")
    out = tmpl.render(value="<script>alert(1)</script>")
    # Filter executed without ImportError (this is the actual regression test)
    assert out, "filter returned empty output"
    # Defence-in-depth: raw <script> never makes it through
    assert "<script>" not in out
    assert "alert(1)" in out  # text content preserved (escaped form)


def test_template_engine_can_load_bundled_templates():
    """Verify the critical bundled templates are reachable via the Jinja2 loader."""
    from robotframework_xlibrary_result.template_engine import TemplateEngine

    engine = TemplateEngine()
    assert engine._env.get_template("base.html") is not None
    assert engine._env.get_template("partials/footer.html") is not None
    assert engine._env.get_template("partials/header.html") is not None


# ─────────────────────────────────────────────────────────────────────────────
# Load Report Config — Robot Framework keyword on the XLibraryResult class
# ─────────────────────────────────────────────────────────────────────────────

def test_load_report_config_keyword_is_callable_from_python(tmp_path):
    """The Robot keyword ``Load Report Config`` is callable directly from
    Python (Robot decorators are no-ops outside a Robot run). It must
    return a fully-resolved config dict by walking up from search_path
    and falling back to the bundled defaults when no project YAML is found.
    """
    from robotframework_xlibrary_result import XLibraryResult

    xr = XLibraryResult()
    cfg = xr.load_report_config(str(tmp_path))

    # Top-level structure
    assert isinstance(cfg, dict)
    for top_key in ("project", "tool", "footer", "report", "screenshot"):
        assert top_key in cfg, f"missing key: {top_key}"

    # Bundled YAML fallback values
    assert cfg["tool"]["name"] == "XLibrary Result"
    assert cfg["project"]["name"] == "Your Project"
    # {year} placeholder must be expanded
    assert "{year}" not in cfg["footer"]["copyright"]


def test_load_report_config_picks_up_project_yaml(tmp_path):
    """When a project ships its own CONFIG/REPORT_CONFIG/report.yaml, the
    keyword must walk up from the test path and pick it up."""
    from robotframework_xlibrary_result import XLibraryResult

    project_yaml = tmp_path / "CONFIG" / "REPORT_CONFIG" / "report.yaml"
    project_yaml.parent.mkdir(parents=True)
    project_yaml.write_text(
        'project:\n'
        '  name: "Customer Project"\n'
        'tool:\n'
        '  version: "v9.9.9"\n',
        encoding="utf-8",
    )

    # Pretend a test file lives inside tmp_path/tests/...
    test_file = tmp_path / "tests" / "suite.robot"
    test_file.parent.mkdir()
    test_file.touch()

    xr = XLibraryResult()
    cfg = xr.load_report_config(str(test_file))

    # Override values from the project YAML
    assert cfg["project"]["name"] == "Customer Project"
    assert cfg["tool"]["version"] == "v9.9.9"
    # Unspecified keys still come from defaults
    assert cfg["tool"]["name"] == "XLibrary Result"


def test_load_report_config_keyword_decorator_attached():
    """The ``@keyword("Load Report Config")`` decorator must register the
    Robot keyword name on the method — Robot Framework relies on the
    ``robot_name`` attribute to expose it as a callable keyword."""
    from robotframework_xlibrary_result import XLibraryResult

    method = XLibraryResult.load_report_config
    assert getattr(method, "robot_name", None) == "Load Report Config", (
        f"@keyword decorator missing or wrong name: {getattr(method, 'robot_name', None)!r}"
    )


def test_load_report_config_accepts_explicit_yaml_path(tmp_path):
    """Mode 1 — when search_path points directly at a .yaml file, the
    keyword must load that file in place of the walk-up search."""
    from robotframework_xlibrary_result import XLibraryResult

    # Create a YAML at an arbitrary location (NOT under CONFIG/REPORT_CONFIG/)
    custom_yaml = tmp_path / "anywhere" / "my-report.yaml"
    custom_yaml.parent.mkdir()
    custom_yaml.write_text(
        'project:\n'
        '  name: "Direct Path Project"\n'
        'tool:\n'
        '  version: "vEXPLICIT"\n'
        'report:\n'
        '  filename: "explicit_report"\n',
        encoding="utf-8",
    )

    xr = XLibraryResult()
    cfg = xr.load_report_config(str(custom_yaml))

    # Values from the explicit YAML
    assert cfg["project"]["name"] == "Direct Path Project"
    assert cfg["tool"]["version"] == "vEXPLICIT"
    assert cfg["report"]["filename"] == "explicit_report"
    # Defaults still merged for missing keys
    assert cfg["tool"]["name"] == "XLibrary Result"


def test_load_report_config_explicit_path_works_with_yml_extension(tmp_path):
    """The ``.yml`` extension is also accepted (not just ``.yaml``)."""
    from robotframework_xlibrary_result import XLibraryResult

    custom_yml = tmp_path / "config.yml"
    custom_yml.write_text(
        'tool:\n  version: "v-from-yml"\n', encoding="utf-8"
    )

    xr = XLibraryResult()
    cfg = xr.load_report_config(str(custom_yml))
    assert cfg["tool"]["version"] == "v-from-yml"


def test_load_report_config_nonexistent_yaml_falls_back(tmp_path):
    """If search_path looks like a YAML path but the file doesn't exist,
    treat it as a regular folder/file path → walk-up → bundled fallback."""
    from robotframework_xlibrary_result import XLibraryResult

    fake_yaml = tmp_path / "ghost.yaml"  # never created
    xr = XLibraryResult()
    cfg = xr.load_report_config(str(fake_yaml))
    # Bundled defaults take over
    assert cfg["tool"]["name"] == "XLibrary Result"
    assert cfg["project"]["name"] == "Your Project"
