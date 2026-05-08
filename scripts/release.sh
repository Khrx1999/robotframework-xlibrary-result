#!/usr/bin/env bash
set -euo pipefail

# ═══════════════════════════════════════════════════════════════════════════
# release.sh — TestPyPI → PyPI → GitHub Release
#
# Usage:
#   bash scripts/release.sh                # prompts for token (input hidden)
#   PYPI_TOKEN=pypi-xxx bash scripts/release.sh        # token via env
#   SKIP_TESTPYPI=1 bash scripts/release.sh            # skip TestPyPI step
#
# Reads token from env var or interactive prompt — never persists to disk.
# ═══════════════════════════════════════════════════════════════════════════

if [[ -z "${PYPI_TOKEN:-}" ]]; then
  echo "→ Paste PyPI token (input hidden, press Enter when done):"
  read -rs PYPI_TOKEN
  echo ""
  if [[ -z "$PYPI_TOKEN" ]]; then
    echo "ERROR: empty token" >&2
    exit 1
  fi
fi

if [[ ! "$PYPI_TOKEN" =~ ^pypi- ]]; then
  echo "ERROR: token must start with 'pypi-'" >&2
  exit 1
fi

VERSION=$(grep -E '^version' pyproject.toml | head -1 | sed -E 's/.*"(.+)".*/\1/')
TAG="v${VERSION}"
echo "→ Releasing version: ${VERSION}"

# ── 1. Verify dist/ matches version ──────────────────────────────────────
EXPECTED_WHEEL="dist/robotframework_xlibrary_result-${VERSION}-py3-none-any.whl"
EXPECTED_SDIST="dist/robotframework_xlibrary_result-${VERSION}.tar.gz"
if [[ ! -f "$EXPECTED_WHEEL" ]] || [[ ! -f "$EXPECTED_SDIST" ]]; then
  echo "ERROR: Expected $EXPECTED_WHEEL and $EXPECTED_SDIST" >&2
  echo "Run: python -m build  (or python setup.py sdist bdist_wheel)" >&2
  ls -la dist/ >&2
  exit 1
fi

# Reject if dist/ has files from other versions (atomic upload safety)
EXTRA=$(find dist -maxdepth 1 -type f ! -name "*${VERSION}*" 2>/dev/null || true)
if [[ -n "$EXTRA" ]]; then
  echo "ERROR: dist/ contains files from other versions:" >&2
  echo "$EXTRA" >&2
  echo "Run: rm -rf dist/ build/ && python -m build" >&2
  exit 1
fi

# ── 2. twine check ───────────────────────────────────────────────────────
echo "→ Running twine check"
python3 -m twine check dist/*

# ── 3. TestPyPI (optional) ───────────────────────────────────────────────
if [[ -z "${SKIP_TESTPYPI:-}" ]]; then
  echo "→ Uploading to TestPyPI (set SKIP_TESTPYPI=1 to skip)"
  TWINE_USERNAME=__token__ TWINE_PASSWORD="$PYPI_TOKEN" \
    python3 -m twine upload --repository testpypi --verbose dist/* \
    || { echo "WARN: TestPyPI upload failed (may be different token); continuing"; }
fi

# ── 4. PyPI public ───────────────────────────────────────────────────────
echo "→ Uploading to PyPI public"
TWINE_USERNAME=__token__ TWINE_PASSWORD="$PYPI_TOKEN" \
  python3 -m twine upload --verbose dist/*

# ── 5. GitHub Release ────────────────────────────────────────────────────
echo "→ Creating GitHub Release for ${TAG}"
if gh release view "$TAG" &>/dev/null; then
  echo "Release ${TAG} already exists — skipping"
else
  RELEASE_NOTES=$(awk "/## \[${VERSION}\]/{flag=1;next}/^## \[/{flag=0}flag" CHANGELOG.md)
  if [[ -z "$RELEASE_NOTES" ]]; then
    RELEASE_NOTES="Release ${TAG}"
  fi
  gh release create "$TAG" \
    --title "${TAG} — Initial public release" \
    --notes "$RELEASE_NOTES" \
    "$EXPECTED_WHEEL" "$EXPECTED_SDIST"
fi

echo ""
echo "✓ Release ${TAG} complete"
echo "  PyPI:    https://pypi.org/project/robotframework-xlibrary-result/${VERSION}/"
echo "  GitHub:  https://github.com/Khrx1999/robotframework-xlibrary-result/releases/tag/${TAG}"
