"""Screenshot annotator — PIL-based overlay rendering.

Tier 1 annotations:
    TextOverlay  — caption strip with auto-wrap and rounded background
    StepBadge    — circular badge with step number + status color

Design principles:
    - Extensible: new annotation types subclass ``Annotation``;
      ``ScreenshotAnnotator._apply_annotation()`` dispatches per type.
    - DPI-aware: font size and padding scale with image resolution.
    - Theme-aware: status colors mapped from result type (PASS/FAIL/etc).
    - Non-destructive composition: renders onto an RGBA overlay layer
      then composites onto the original — preserves source pixel quality.
    - Resilient: per-annotation failures are logged but don't abort
      the whole annotation pass.

Future extensions (architecture stubs):
    HighlightBox(bbox=(x,y,w,h), color=..., label=...)   — Tier 2
    ClickIndicator(x, y, ripple=True)                    — Tier 2
    RedactionMask(selectors|patterns, method="blur")     — Tier 2
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import ClassVar

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError as e:
    raise ImportError(
        "Pillow is required for screenshot annotation. "
        "Install with: pip install Pillow"
    ) from e


# ─── Status Theme ────────────────────────────────────────────────────────────

STATUS_COLORS: dict[str, tuple[int, int, int]] = {
    "PASS":    (34, 197, 94),     # green-500
    "FAIL":    (239, 68, 68),     # red-500
    "INFO":    (59, 130, 246),    # blue-500
    "WARNING": (251, 146, 60),    # orange-400
    "DEFAULT": (107, 114, 128),   # gray-500
}


# ─── Annotation dataclasses ──────────────────────────────────────────────────

@dataclass
class Annotation:
    """Base class for all screenshot annotations.

    Subclass and add a matching ``_apply_*`` method on
    ``ScreenshotAnnotator`` to introduce new annotation types.
    """
    pass


@dataclass
class TextOverlay(Annotation):
    """Caption strip with main text + optional smaller subtitle.

    Layout (centered):
        ┌──────────────────────────┐
        │  Main text (large)       │  ← font_size, text_color
        │  Subtitle (small, dim)   │  ← subtitle_font_size, subtitle_color
        └──────────────────────────┘

    Args:
        text: Main caption text (large).
        subtitle: Smaller secondary text below main (e.g. timestamp).
                  Empty string disables it.
        position: ``top``, ``bottom``, ``top-left``, ``top-right``,
                  ``bottom-left``, ``bottom-right``. Defaults ``bottom``.
        bg_color: RGB tuple for background fill.
        text_color: RGB tuple for main text.
        subtitle_color: RGB tuple for subtitle (typically dimmer than text).
        font_size: Main font size in pixels (auto-scales with image DPI).
        subtitle_font_size: Subtitle font size (smaller).
        padding: Inner padding around text block.
        max_width_ratio: Max width as ratio of image width (0.0 - 1.0).
    """

    text: str
    subtitle: str = ""
    position: str = "bottom"
    bg_color: tuple[int, int, int] = (24, 24, 27)             # zinc-900
    text_color: tuple[int, int, int] = (250, 250, 250)        # zinc-50
    subtitle_color: tuple[int, int, int] = (161, 161, 170)    # zinc-400
    font_size: int = 18
    subtitle_font_size: int = 13
    padding: int = 14
    max_width_ratio: float = 0.96


@dataclass
class StepBadge(Annotation):
    """Pill-shaped badge displaying step progress with status color.

    Layout adapts to content:
        - Number only:           [ 5 ]
        - With total (recommended): [ 5/8 ]
        - With status icon (PASS/FAIL/WARNING):  [✓ 5/8]
        - INFO status: no icon shown (color alone signals INFO)

    Args:
        step_number: 1-indexed step counter (the N).
        total: Total steps in the test case (the M of "N/M"). If None,
               renders just the number.
        status: One of ``PASS``, ``FAIL``, ``INFO``, ``WARNING``. INFO
                renders without an icon (icon is reserved for non-default states).
        position: Corner position. Defaults ``top-left``.
        size: Badge HEIGHT in pixels (auto-scales with DPI). Width is
              computed from text content + padding.
        show_status_icon: If True, render status glyph (✓/✗/⚠) before number
                          for PASS/FAIL/WARNING. INFO never shows an icon.
    """

    step_number: int
    total: int | None = None
    status: str = "INFO"
    position: str = "top-left"
    size: int = 56
    show_status_icon: bool = True


# ─── Annotator ───────────────────────────────────────────────────────────────

class ScreenshotAnnotator:
    """Apply annotations to a screenshot image in-place.

    Usage::

        annotator = ScreenshotAnnotator()
        annotator.annotate("step_1.png", [
            StepBadge(step_number=1, status="PASS"),
            TextOverlay(text="Click Login Button"),
        ])

    To add new annotation types:
        1. Define a new ``@dataclass`` subclass of ``Annotation``.
        2. Add an ``_apply_<typename>`` method here.
        3. Wire it up in ``_apply_annotation()``.
    """

    # System font candidates — first match wins
    _FONT_CANDIDATES: ClassVar[list[str]] = [
        "/System/Library/Fonts/Helvetica.ttc",                       # macOS
        "/System/Library/Fonts/HelveticaNeue.ttc",                   # macOS
        "/System/Library/Fonts/Supplemental/Arial.ttf",              # macOS
        "C:\\Windows\\Fonts\\arial.ttf",                             # Windows
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",           # Linux
        "/usr/share/fonts/TTF/DejaVuSans.ttf",                       # Linux
    ]

    # Reference image width for DPI scaling — values are calibrated for this width
    _REFERENCE_WIDTH: ClassVar[int] = 1920

    def __init__(self, font_path: str | None = None) -> None:
        self.font_path = font_path or self._find_font()

    @classmethod
    def _find_font(cls) -> str | None:
        for path in cls._FONT_CANDIDATES:
            if os.path.exists(path):
                return path
        logging.warning(
            "[ScreenshotAnnotator] No system font found — text rendering will use PIL default"
        )
        return None

    def _get_font(self, size: int):
        """Load a font at the given size, falling back to PIL default."""
        if self.font_path:
            try:
                return ImageFont.truetype(self.font_path, size)
            except Exception as e:
                logging.warning(
                    f"[ScreenshotAnnotator] Failed to load font {self.font_path}: {e}"
                )
        return ImageFont.load_default()

    def _scale(self, base_value: int, image_width: int) -> int:
        """DPI-aware scaling: returns base_value adjusted for image resolution."""
        ratio = image_width / self._REFERENCE_WIDTH
        return max(1, int(base_value * ratio))

    # ─── Public API ─────────────────────────────────────────────────────────

    def annotate(self, image_path: str, annotations: list[Annotation]) -> str:
        """Apply annotations to the image at ``image_path`` in-place.

        Returns the same path. If annotation fails entirely, the original
        image is preserved. Per-annotation failures are logged.
        """
        if not annotations:
            return image_path

        try:
            with Image.open(image_path) as src:
                img = src.convert("RGBA")
            overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))

            for ann in annotations:
                try:
                    self._apply_annotation(overlay, ann, img.size)
                except Exception as e:
                    logging.warning(
                        f"[ScreenshotAnnotator] Failed to apply {type(ann).__name__}: {e}"
                    )

            composited = Image.alpha_composite(img, overlay)

            # Preserve original format
            ext = os.path.splitext(image_path)[1].lower()
            if ext in (".jpg", ".jpeg"):
                composited.convert("RGB").save(image_path, "JPEG", quality=95)
            else:
                composited.save(image_path, "PNG")

            return image_path
        except Exception as e:
            logging.error(f"[ScreenshotAnnotator] annotate() failed: {e}")
            return image_path

    # ─── Dispatcher ─────────────────────────────────────────────────────────

    def _apply_annotation(
        self,
        overlay: Image.Image,
        ann: Annotation,
        image_size: tuple[int, int],
    ) -> None:
        """Dispatch annotation to its renderer.

        Future annotation types are added here:
            elif isinstance(ann, HighlightBox):
                self._apply_highlight_box(overlay, ann, image_size)
            elif isinstance(ann, ClickIndicator):
                self._apply_click_indicator(overlay, ann, image_size)
        """
        if isinstance(ann, TextOverlay):
            self._apply_text_overlay(overlay, ann, image_size)
        elif isinstance(ann, StepBadge):
            self._apply_step_badge(overlay, ann, image_size)
        else:
            logging.warning(
                f"[ScreenshotAnnotator] Unsupported annotation type: {type(ann).__name__}"
            )

    # ─── Renderers ──────────────────────────────────────────────────────────

    def _apply_text_overlay(
        self,
        overlay: Image.Image,
        ann: TextOverlay,
        image_size: tuple[int, int],
    ) -> None:
        img_w, _img_h = image_size
        padding = self._scale(ann.padding, img_w)
        main_size = self._scale(ann.font_size, img_w)
        sub_size = self._scale(ann.subtitle_font_size, img_w)
        gap = self._scale(4, img_w)

        main_font = self._get_font(main_size)
        sub_font = self._get_font(sub_size) if ann.subtitle else None

        max_text_w = int(img_w * ann.max_width_ratio - 2 * padding)
        wrapped_main = self._wrap_text(ann.text, main_font, max_text_w)
        wrapped_sub = (
            self._wrap_text(ann.subtitle, sub_font, max_text_w)
            if ann.subtitle and sub_font else ""
        )

        draw = ImageDraw.Draw(overlay)

        # Measure main text
        main_bbox = self._safe_textbbox(draw, wrapped_main, main_font)
        main_w = main_bbox[2] - main_bbox[0]
        main_h = main_bbox[3] - main_bbox[1]

        # Measure subtitle (if present)
        if wrapped_sub and sub_font:
            sub_bbox = self._safe_textbbox(draw, wrapped_sub, sub_font)
            sub_w = sub_bbox[2] - sub_bbox[0]
            sub_h = sub_bbox[3] - sub_bbox[1]
            block_w = max(main_w, sub_w)
            block_h = main_h + gap + sub_h
        else:
            sub_bbox = None
            sub_w = sub_h = 0
            block_w = main_w
            block_h = main_h

        box_w = block_w + 2 * padding
        box_h = block_h + 2 * padding
        x, y = self._compute_position(ann.position, image_size, (box_w, box_h))

        # Rounded translucent background
        radius = max(6, padding // 2 + 2)
        self._draw_rounded_rect(
            draw,
            (x, y, x + box_w, y + box_h),
            radius=radius,
            fill=(*ann.bg_color, 215),
        )

        # Main text — horizontally centered within the box
        main_x = x + (box_w - main_w) // 2 - main_bbox[0]
        main_y = y + padding - main_bbox[1]
        draw.multiline_text(
            (main_x, main_y),
            wrapped_main,
            fill=(*ann.text_color, 255),
            font=main_font,
            spacing=4,
            align="center",
        )

        # Subtitle — centered below main with dimmer color
        if wrapped_sub and sub_font and sub_bbox:
            sub_x = x + (box_w - sub_w) // 2 - sub_bbox[0]
            sub_y = y + padding + main_h + gap - sub_bbox[1]
            draw.multiline_text(
                (sub_x, sub_y),
                wrapped_sub,
                fill=(*ann.subtitle_color, 230),
                font=sub_font,
                spacing=2,
                align="center",
            )

    @staticmethod
    def _safe_textbbox(draw, text: str, font) -> tuple[int, int, int, int]:
        """Wrap textbbox call with a sane fallback if PIL fails."""
        try:
            return draw.multiline_textbbox((0, 0), text, font=font, spacing=4)
        except Exception:
            try:
                return draw.textbbox((0, 0), text, font=font)
            except Exception:
                return (0, 0, len(text) * 10, 16)

    def _apply_step_badge(
        self,
        overlay: Image.Image,
        ann: StepBadge,
        image_size: tuple[int, int],
    ) -> None:
        img_w, _img_h = image_size
        height = self._scale(ann.size, img_w)
        margin = self._scale(20, img_w)
        radius = height // 2

        status_key = (ann.status or "INFO").upper()
        color = STATUS_COLORS.get(status_key, STATUS_COLORS["DEFAULT"])

        # INFO never shows an icon — the blue color alone signals INFO
        show_icon = ann.show_status_icon and status_key != "INFO"

        # Compose the number text — "N/total" if total set, else just "N"
        num_text = (
            f"{ann.step_number}/{ann.total}"
            if ann.total is not None
            else str(ann.step_number)
        )
        num_size = max(14, int(height * 0.46))
        num_font = self._get_font(num_size)

        # Compute width adaptively from actual content
        draw = ImageDraw.Draw(overlay)
        num_bbox = self._safe_textbbox(draw, num_text, num_font)
        num_w = num_bbox[2] - num_bbox[0]
        num_h = num_bbox[3] - num_bbox[1]

        h_padding = max(int(height * 0.30), 12)
        gap_icon_num = max(int(height * 0.12), 6)
        icon_size = int(height * 0.46) if show_icon else 0

        width = (
            (icon_size + gap_icon_num + num_w + 2 * h_padding)
            if show_icon
            else (num_w + 2 * h_padding)
        )
        # Ensure minimum width for short labels (single digit etc.)
        width = max(width, height)

        x, y = self._compute_position(ann.position, image_size, (width, height), margin=margin)

        # Pill background with semi-transparent fill
        self._draw_rounded_rect(
            draw,
            (x, y, x + width, y + height),
            radius=radius,
            fill=(*color, 235),
        )
        try:
            draw.rounded_rectangle(
                (x, y, x + width, y + height),
                radius=radius,
                outline=(255, 255, 255, 255),
                width=max(1, height // 24),
            )
        except (AttributeError, TypeError):
            pass

        # Render icon (if applicable) + number text
        if show_icon:
            icon_x = x + h_padding
            icon_y = y + (height - icon_size) // 2
            self._draw_status_glyph(
                draw, status_key,
                icon_x, icon_y, icon_size,
                color=(255, 255, 255, 255),
            )
            num_x = icon_x + icon_size + gap_icon_num - num_bbox[0]
        else:
            num_x = x + (width - num_w) // 2 - num_bbox[0]

        num_y = y + (height - num_h) // 2 - num_bbox[1]
        draw.text(
            (num_x, num_y),
            num_text,
            fill=(255, 255, 255, 255),
            font=num_font,
        )

    @staticmethod
    def _draw_status_glyph(
        draw: ImageDraw.ImageDraw,
        status: str,
        x: int,
        y: int,
        size: int,
        color: tuple[int, int, int, int] = (255, 255, 255, 255),
    ) -> None:
        """Draw status glyph (✓/✗/ℹ/⚠) using vector primitives.

        Avoids font glyph availability issues — works on any system.
        """
        stroke_w = max(2, size // 7)
        cx = x + size // 2
        cy = y + size // 2
        s = size // 5  # inset margin

        if status == "PASS":
            # Checkmark: down-stroke + up-stroke
            draw.line(
                [(x + s, cy + s // 2), (cx - s // 3, y + size - s)],
                fill=color, width=stroke_w,
            )
            draw.line(
                [(cx - s // 3, y + size - s), (x + size - s, y + s)],
                fill=color, width=stroke_w,
            )
        elif status == "FAIL":
            # X mark — two crossing diagonals
            draw.line(
                [(x + s, y + s), (x + size - s, y + size - s)],
                fill=color, width=stroke_w,
            )
            draw.line(
                [(x + size - s, y + s), (x + s, y + size - s)],
                fill=color, width=stroke_w,
            )
        elif status == "WARNING":
            # Triangle outline + exclamation bar
            triangle = [
                (cx, y + s),
                (x + size - s, y + size - s),
                (x + s, y + size - s),
            ]
            draw.polygon(triangle, outline=color, width=stroke_w)
            # Exclamation bar
            bar_top = y + s + size // 4
            bar_bottom = y + size - s - size // 5
            draw.line([(cx, bar_top), (cx, bar_bottom)], fill=color, width=stroke_w)
            # Exclamation dot
            dot_r = max(1, stroke_w // 2)
            draw.ellipse(
                (cx - dot_r, bar_bottom + dot_r, cx + dot_r, bar_bottom + 3 * dot_r),
                fill=color,
            )
        else:  # INFO or DEFAULT — letter "i"
            # Dot at top
            dot_r = max(2, size // 10)
            draw.ellipse(
                (cx - dot_r, y + s, cx + dot_r, y + s + 2 * dot_r),
                fill=color,
            )
            # Bar below
            bar_top = y + s + 3 * dot_r
            bar_bottom = y + size - s
            draw.line([(cx, bar_top), (cx, bar_bottom)], fill=color, width=stroke_w)

    # ─── Helpers ────────────────────────────────────────────────────────────

    def _wrap_text(self, text: str, font, max_width: int) -> str:
        """Word-wrap text. Preserves explicit ``\\n`` line breaks."""
        result_lines: list[str] = []
        for paragraph in text.split("\n"):
            words = paragraph.split()
            if not words:
                result_lines.append("")
                continue
            current = words[0]
            for word in words[1:]:
                test = f"{current} {word}"
                width = (
                    font.getlength(test)
                    if hasattr(font, "getlength")
                    else font.getsize(test)[0]
                )
                if width <= max_width:
                    current = test
                else:
                    result_lines.append(current)
                    current = word
            result_lines.append(current)
        return "\n".join(result_lines)

    def _compute_position(
        self,
        position: str,
        image_size: tuple[int, int],
        box_size: tuple[int, int],
        margin: int | None = None,
    ) -> tuple[int, int]:
        """Compute (x, y) anchor for a box of ``box_size`` within ``image_size``."""
        img_w, img_h = image_size
        box_w, box_h = box_size
        m = margin if margin is not None else self._scale(20, img_w)

        positions = {
            "top":          ((img_w - box_w) // 2, m),
            "bottom":       ((img_w - box_w) // 2, img_h - box_h - m),
            "top-left":     (m, m),
            "top-right":    (img_w - box_w - m, m),
            "bottom-left":  (m, img_h - box_h - m),
            "bottom-right": (img_w - box_w - m, img_h - box_h - m),
        }
        return positions.get(position, positions["bottom"])

    @staticmethod
    def _draw_rounded_rect(
        draw: ImageDraw.ImageDraw,
        xy: tuple[int, int, int, int],
        radius: int,
        fill: tuple[int, int, int, int],
    ) -> None:
        """Draw a rounded rectangle. Falls back to plain rect on older Pillow."""
        try:
            draw.rounded_rectangle(xy, radius=radius, fill=fill)
        except AttributeError:
            draw.rectangle(xy, fill=fill)
