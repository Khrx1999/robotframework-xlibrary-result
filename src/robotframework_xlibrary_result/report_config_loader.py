"""Report config loader — reads CONFIG/REPORT_CONFIG/report.yaml.

Resolution order for report config:

1. Caller passes an explicit config dict / path → used as-is.
2. Walk up from the test file path looking for ``CONFIG/REPORT_CONFIG/report.yaml``
   (compatible with the Automate V3 directory layout).
3. Falls back to the package-bundled ``defaults/report.yaml`` (always present
   after ``pip install``).

Missing keys are filled from :data:`DEFAULT_CONFIG`.
"""
import base64
import copy
import logging
import mimetypes
from datetime import datetime
from pathlib import Path

from .config_loader import load_config

logger = logging.getLogger(__name__)

#: Path to the package-bundled default report.yaml — always exists after install.
_BUNDLED_DEFAULT_YAML: Path = Path(__file__).resolve().parent / "defaults" / "report.yaml"

# Default config values (used when report.yaml is missing or incomplete).
# These mirror the bundled defaults/report.yaml so behaviour is identical
# whether YAML loading succeeds or falls through to this Python dict.
DEFAULT_CONFIG = {
    "project": {
        "name": "Your Project",
        "logo": "",
        "subtitle": "Automated Quality Reporting",
    },
    "tool": {
        "name": "XLibrary Result",
        "abbreviation": "XR",
        "version": "v1.0.1",
    },
    "footer": {
        "powered_by": "Powered by Robot Framework",
        "copyright": "\u00a9 {year} Your Organisation",
    },
    "report": {
        "date_format": "%Y-%m-%d %H:%M:%S",
        "auto_open": False,
        "filename": "test_result",
    },
    "screenshot": {
        "annotation": {
            "enabled": True,
            "text_overlay": {
                "enabled": True,
                "position": "bottom",
                "content": "{step_title}",
                "subtitle": "{timestamp}",
                "font_size": 18,
                "subtitle_font_size": 13,
                "bg_color": [24, 24, 27],
                "text_color": [250, 250, 250],
                "subtitle_color": [161, 161, 170],
                "max_width_ratio": 0.96,
                "timestamp_format": "%Y-%m-%d %H:%M",
            },
            "step_badge": {
                "enabled": True,
                "position": "top-left",
                "size": 56,
                "show_status_icon": True,
            },
        },
    },
}


def load_report_config(test_file_path):
    """Load report config from CONFIG/REPORT_CONFIG/report.yaml.

    Walks up from test_file_path to find the project root (directory
    containing CONFIG/), then loads report.yaml. Missing keys are filled
    from DEFAULT_CONFIG.

    Args:
        test_file_path: Path to the test .robot file or project directory

    Returns:
        dict: Report configuration with all defaults applied
    """
    config_path = _find_report_yaml(test_file_path)

    if not config_path:
        # Fall back to the package-bundled defaults/report.yaml so that pip
        # users get a working config out-of-the-box, even with no project
        # CONFIG/REPORT_CONFIG/report.yaml present.
        if _BUNDLED_DEFAULT_YAML.exists():
            logger.info(
                "No project report.yaml found — using bundled defaults at %s",
                _BUNDLED_DEFAULT_YAML,
            )
            raw = load_config(_BUNDLED_DEFAULT_YAML)
            config = _merge_with_defaults(raw)
            config_path = _BUNDLED_DEFAULT_YAML
        else:
            logger.info("No report.yaml found, using DEFAULT_CONFIG")
            config = _deep_copy_defaults()
    else:
        raw = load_config(config_path)
        config = _merge_with_defaults(raw)

    # Resolve dynamic values
    year = str(datetime.now().year)
    if "footer" in config and "copyright" in config["footer"]:
        config["footer"]["copyright"] = config["footer"]["copyright"].replace("{year}", year)

    # Resolve logo (URL passthrough, local file → base64)
    if "project" in config:
        project_root = _resolve_project_root(config_path, test_file_path)
        config["project"]["logo_src"] = resolve_logo(
            config["project"].get("logo", ""), project_root
        )

    return config


def _resolve_project_root(config_path, test_file_path):
    """Pick the directory used to resolve relative ``project.logo`` paths.

    - When ``config_path`` lives at ``<root>/CONFIG/REPORT_CONFIG/report.yaml``
      (the conventional walk-up layout), the project root is three levels up.
    - When ``config_path`` is anywhere else (explicit YAML mode, or the
      bundled defaults), use the YAML's own directory as the anchor.
    - Fallback: the test file's parent directory, then ``cwd``.
    """
    if config_path:
        parent = config_path.parent
        if parent.name == "REPORT_CONFIG" and parent.parent.name == "CONFIG":
            return parent.parent.parent
        return parent
    if test_file_path:
        return Path(test_file_path).resolve().parent
    return Path.cwd()


def _find_report_yaml(test_file_path):
    """Resolve a config-YAML location.

    Two modes:

    1. **Explicit YAML path** — when *test_file_path* points to an existing
       file with a ``.yaml`` or ``.yml`` extension, return it directly. This
       lets callers do ``Load Report Config /path/to/my-config.yaml`` to
       skip the project walk-up entirely.
    2. **Walk-up mode** (default) — treat *test_file_path* as a test file
       or project directory and walk up to 10 levels looking for
       ``CONFIG/REPORT_CONFIG/report.yaml``.

    Returns the resolved ``Path`` or ``None`` when nothing matches.
    """
    p = Path(test_file_path).resolve()

    # Mode 1 — explicit YAML file
    if p.is_file() and p.suffix.lower() in (".yaml", ".yml"):
        return p

    # Mode 2 — walk up looking for CONFIG/REPORT_CONFIG/report.yaml
    search_path = p.parent if p.is_file() else p
    for _ in range(10):  # Max 10 levels up
        candidate = search_path / "CONFIG" / "REPORT_CONFIG" / "report.yaml"
        if candidate.exists():
            return candidate
        if search_path == search_path.parent:
            break
        search_path = search_path.parent

    return None


def _deep_copy_defaults():
    """Return a deep copy of DEFAULT_CONFIG."""
    return copy.deepcopy(DEFAULT_CONFIG)


def _merge_with_defaults(raw):
    """Merge loaded config with defaults for missing keys.

    Only merges dict sections — non-dict values in YAML are ignored
    with a warning to prevent cryptic crashes.
    """
    result = copy.deepcopy(DEFAULT_CONFIG)
    for section, defaults in DEFAULT_CONFIG.items():
        if section not in raw:
            continue
        if isinstance(defaults, dict) and isinstance(raw[section], dict):
            result[section].update(raw[section])
        elif isinstance(defaults, dict) and not isinstance(raw[section], dict):
            logger.warning(
                f"report.yaml: '{section}' should be a dict but got "
                f"{type(raw[section]).__name__}, using defaults"
            )
        else:
            result[section] = raw[section]
    return result


def resolve_logo(logo_value, project_root):
    """Resolve logo to a src-ready string.

    Args:
        logo_value: URL string or local file path
        project_root: Base directory for resolving relative paths

    Returns:
        str: URL, data:image/...;base64,... string, or empty string
    """
    if not logo_value:
        return ""

    # URL — use directly
    if logo_value.startswith(("http://", "https://")):
        return logo_value

    # Local path — resolve and base64 encode
    logo_path = Path(logo_value)
    if not logo_path.is_absolute():
        logo_path = project_root / logo_path

    if not logo_path.exists():
        logger.warning(f"Logo file not found: {logo_path}")
        return ""

    try:
        mime_type = mimetypes.guess_type(str(logo_path))[0] or "image/png"
        with open(logo_path, "rb") as f:
            encoded = base64.b64encode(f.read()).decode("utf-8")
        return f"data:{mime_type};base64,{encoded}"
    except Exception as e:
        logger.warning(f"Failed to encode logo {logo_path}: {e}")
        return ""


def get_project_name_from_path(test_file_path):
    """Extract project name from test file path.

    Looks for PROJECTS/{name}/... pattern.

    Args:
        test_file_path: Path to test file

    Returns:
        str: Project name or directory name as fallback
    """
    parts = Path(test_file_path).resolve().parts
    for i, part in enumerate(parts):
        if part == "PROJECTS" and i + 1 < len(parts):
            return parts[i + 1]
    # Fallback: use parent directory name
    path = Path(test_file_path).resolve()
    if path.is_file():
        return path.parent.name
    return path.name
