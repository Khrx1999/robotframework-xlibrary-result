"""Screenshot enhancement modules for XLibraryResult.

Provides post-capture annotation/enhancement of screenshots taken by
``step_logger.py``. Designed for extensibility — new annotation types
slot in via the ``Annotation`` base class + dispatcher pattern.

Modules:
    annotator   — Tier 1 implemented: TextOverlay, StepBadge
    highlighter — Tier 2 future: HighlightBox (element bounding box)
    redactor    — Tier 2 future: PII / sensitive data masking
    differ      — Tier 3 future: before/after diff overlay

Public API:
    >>> from screenshot_enhancer import (
    ...     ScreenshotAnnotator, TextOverlay, StepBadge,
    ... )
    >>> annotator = ScreenshotAnnotator()
    >>> annotator.annotate("step_1.png", [
    ...     StepBadge(step_number=1, status="PASS"),
    ...     TextOverlay(text="Click Login Button"),
    ... ])
"""

from .annotator import (
    Annotation,
    ScreenshotAnnotator,
    StepBadge,
    TextOverlay,
)

__all__ = [
    "Annotation",
    "ScreenshotAnnotator",
    "StepBadge",
    "TextOverlay",
]
