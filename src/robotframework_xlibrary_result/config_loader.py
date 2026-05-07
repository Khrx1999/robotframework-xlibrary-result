"""Unified config file loader — single source of truth for YAML/JSON loading."""
import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def load_config_with_env(path, env=None):
    """Load base config and deep-merge with environment-specific override file.

    Convention: base ``test_data.json`` + override ``test_data.SIT.json``
    Override file needs to contain ONLY the fields that differ per environment.

    For TEST_CASES lists: merges by matching ``TEST_CASE_ID``.
    New IDs in the override are appended; existing IDs are deep-merged field-by-field.

    Args:
        path: Base config file path (.json / .yaml / .yml)
        env:  Environment name e.g. ``"SIT"``, ``"UAT"`` (case-insensitive). If None
              or empty string, returns base config unchanged.

    Returns:
        dict: Merged configuration
    """
    base = load_config(path)
    if not env:
        return base

    path = Path(path)
    # Try uppercase then lowercase suffix (test_data.SIT.json → test_data.sit.json)
    for suffix_case in [env.upper(), env.lower()]:
        env_path = path.parent / f"{path.stem}.{suffix_case}{path.suffix}"
        if env_path.exists():
            override = load_config(env_path)
            logger.info(f"[SmartTestData] Merging env override: {env_path.name}")
            return _deep_merge(base, override)

    logger.debug(f"[SmartTestData] No override found for env='{env}' at {path.parent} — using base")
    return base


def _deep_merge(base, override):
    """Recursively merge override into base.

    - dicts: recurse key-by-key
    - TEST_CASES list: merge by TEST_CASE_ID (see _merge_test_cases)
    - everything else: override wins
    """
    if not isinstance(base, dict) or not isinstance(override, dict):
        return override
    result = dict(base)
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        elif key == "TEST_CASES" and isinstance(result.get(key), list) and isinstance(value, list):
            result[key] = _merge_test_cases(result[key], value)
        else:
            result[key] = value
    return result


def _merge_test_cases(base_cases, override_cases):
    """Merge TEST_CASES lists by TEST_CASE_ID.

    Rules:
    - Matching ID  → deep-merge fields (override wins per field)
    - New ID in override → append to end of base list
    - Order preserved: base order first, then new-only override entries
    """
    # Build ordered dict from base to preserve original order
    result = {tc["TEST_CASE_ID"]: dict(tc) for tc in base_cases
              if isinstance(tc, dict) and "TEST_CASE_ID" in tc}
    new_entries = []

    for oc in override_cases:
        if not isinstance(oc, dict) or "TEST_CASE_ID" not in oc:
            continue
        tc_id = oc["TEST_CASE_ID"]
        if tc_id in result:
            result[tc_id] = _deep_merge(result[tc_id], oc)  # merge into existing
        else:
            new_entries.append(oc)  # brand-new test case for this env

    return list(result.values()) + new_entries


def load_config(path):
    """Load configuration from YAML or JSON file.

    Auto-detects format from file extension. For unknown extensions,
    tries JSON first then YAML.

    Args:
        path: Path to .yaml, .yml, or .json file (str or Path)

    Returns:
        dict: Parsed configuration

    Raises:
        FileNotFoundError: If file doesn't exist
        ValueError: If file content is invalid
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")

    content = path.read_text(encoding="utf-8")
    ext = path.suffix.lower()

    if ext in (".yaml", ".yml"):
        return _load_yaml(content, path)
    elif ext == ".json":
        return _load_json(content, path)
    else:
        # Try JSON first, then YAML
        try:
            return _load_json(content, path)
        except ValueError:
            return _load_yaml(content, path)


def _load_yaml(content, path):
    """Load YAML with clear error messages."""
    try:
        import yaml
    except ImportError:
        raise ImportError(
            f"PyYAML required to load {path.name}: pip install pyyaml"
        )
    try:
        data = yaml.safe_load(content)
        if data is None:
            return {}
        return data
    except yaml.YAMLError as e:
        raise ValueError(f"Invalid YAML in {path.name}: {e}")


def _load_json(content, path):
    """Load JSON with clear error messages."""
    try:
        return json.loads(content)
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON in {path.name}: {e}")
