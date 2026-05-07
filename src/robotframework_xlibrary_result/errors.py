# -*- coding: utf-8 -*-
"""
errors.py
---------
ระบบจัดการข้อผิดพลาดกลาง (Centralized Error Handling) สำหรับ xlibrary_result

ข้อความแจ้งข้อผิดพลาดเป็นภาษาไทยทั้งหมด เพื่อให้ทีม QA เข้าใจปัญหาได้ทันที

Custom Exceptions:
    XLibraryResultError       — Base exception สำหรับทุก error ใน library
    ImageDecodeError          — ถอดรหัสภาพล้มเหลว (PIL / OpenCV / imageio)
    ImageComparisonError      — เปรียบเทียบภาพล้มเหลว
    TemplateRenderError       — Render template ล้มเหลว
    ReportGenerationError     — สร้าง HTML report ล้มเหลว
    DataComparisonError       — เปรียบเทียบข้อมูลล้มเหลว
    SchemaValidationError     — ตรวจสอบ JSON Schema ล้มเหลว
    StepLoggingError          — บันทึก step ล้มเหลว
    ApiLoggingError           — บันทึก API request/response ล้มเหลว
    FileOperationError        — อ่าน/เขียนไฟล์ล้มเหลว
    ScreenshotError           — จับภาพหน้าจอล้มเหลว
    ConfigurationError        — ค่า configuration ไม่ถูกต้อง
"""

from __future__ import annotations

import logging
from typing import Any

__all__ = [
    # Base
    "XLibraryResultError",
    # Domain exceptions
    "ImageDecodeError",
    "ImageComparisonError",
    "TemplateRenderError",
    "ReportGenerationError",
    "DataComparisonError",
    "SchemaValidationError",
    "StepLoggingError",
    "ApiLoggingError",
    "ApiTestError",
    "FileOperationError",
    "ScreenshotError",
    "ConfigurationError",
    # Helper
    "ErrorMessages",
]

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Base Exception
# ---------------------------------------------------------------------------

class XLibraryResultError(Exception):
    """ข้อผิดพลาดพื้นฐานสำหรับ xlibrary_result ทั้งหมด

    Attributes:
        message: ข้อความแจ้งข้อผิดพลาดภาษาไทย
        details: รายละเอียดเพิ่มเติม (dict / str / None)
    """

    def __init__(self, message: str, details: Any = None) -> None:
        self.message: str = message
        self.details: Any = details
        super().__init__(self._format_message())

    def _format_message(self) -> str:
        if self.details:
            return f"{self.message} | รายละเอียด: {self.details}"
        return self.message


# ---------------------------------------------------------------------------
# Domain Exceptions
# ---------------------------------------------------------------------------

class ImageDecodeError(XLibraryResultError):
    """ไม่สามารถถอดรหัสภาพได้ — ทุก decoder (PIL / OpenCV / imageio) ล้มเหลว"""

    def __init__(self, message: str = "ถอดรหัสภาพล้มเหลว", details: Any = None) -> None:
        super().__init__(message, details)


class ImageComparisonError(XLibraryResultError):
    """เกิดข้อผิดพลาดระหว่างเปรียบเทียบภาพ"""

    def __init__(self, message: str = "เปรียบเทียบภาพล้มเหลว", details: Any = None) -> None:
        super().__init__(message, details)


class TemplateRenderError(XLibraryResultError):
    """ไม่สามารถ render Jinja2 template ได้"""

    def __init__(self, message: str = "Render template ล้มเหลว", details: Any = None) -> None:
        super().__init__(message, details)


class ReportGenerationError(XLibraryResultError):
    """ไม่สามารถสร้าง HTML report ได้"""

    def __init__(self, message: str = "สร้าง HTML report ล้มเหลว", details: Any = None) -> None:
        super().__init__(message, details)


class DataComparisonError(XLibraryResultError):
    """เปรียบเทียบข้อมูลล้มเหลว (dict / list deep-diff)"""

    def __init__(self, message: str = "เปรียบเทียบข้อมูลล้มเหลว", details: Any = None) -> None:
        super().__init__(message, details)


class SchemaValidationError(XLibraryResultError):
    """ตรวจสอบ JSON Schema ล้มเหลว"""

    def __init__(self, message: str = "ตรวจสอบ JSON Schema ล้มเหลว", details: Any = None) -> None:
        super().__init__(message, details)


class StepLoggingError(XLibraryResultError):
    """บันทึก step ไปยัง report ล้มเหลว"""

    def __init__(self, message: str = "บันทึก step ล้มเหลว", details: Any = None) -> None:
        super().__init__(message, details)


class ApiLoggingError(XLibraryResultError):
    """บันทึก API request / response ล้มเหลว"""

    def __init__(self, message: str = "บันทึก API log ล้มเหลว", details: Any = None) -> None:
        super().__init__(message, details)


class FileOperationError(XLibraryResultError):
    """อ่าน / เขียน / สร้างไฟล์ล้มเหลว"""

    def __init__(self, message: str = "ดำเนินการกับไฟล์ล้มเหลว", details: Any = None) -> None:
        super().__init__(message, details)


class ScreenshotError(XLibraryResultError):
    """จับภาพหน้าจอล้มเหลว"""

    def __init__(self, message: str = "จับภาพหน้าจอล้มเหลว", details: Any = None) -> None:
        super().__init__(message, details)


class ConfigurationError(XLibraryResultError):
    """ค่า configuration ไม่ถูกต้อง"""

    def __init__(self, message: str = "ค่าการตั้งค่าไม่ถูกต้อง", details: Any = None) -> None:
        super().__init__(message, details)


class ApiTestError(XLibraryResultError):
    """ข้อผิดพลาดในการเรียก API ระหว่างทดสอบ — เก็บ context ครบสำหรับ HTML report

    Attributes:
        method: HTTP method (GET, POST, ...)
        url: Full request URL
        env: Environment name (DEV/SIT/UAT/PROD)
        endpoint_key: Logical endpoint name from api_endpoints.yaml
        request_headers: Sanitized request headers
        request_body: Sanitized request body
        cause: Underlying exception (requests.RequestException, etc.)

    ใช้แทน RuntimeError ใน ApiTestDriven เพื่อให้ HTML report render
    rich error card พร้อม drill-down เข้า request/response
    """

    def __init__(
        self,
        *,
        method: str,
        url: str,
        env: str | None = None,
        endpoint_key: str | None = None,
        request_headers: Any = None,
        request_body: Any = None,
        cause: BaseException | None = None,
    ) -> None:
        self.method = method
        self.url = url
        self.env = env or "unknown"
        self.endpoint_key = endpoint_key or "unknown"
        self.request_headers = request_headers
        self.request_body = request_body
        self.cause = cause

        cause_class = type(cause).__name__ if cause else "ApiTestError"
        cause_msg = str(cause) if cause else ""
        message = (
            f"API call failed: {method} {url} "
            f"[env={self.env}, endpoint={self.endpoint_key}] "
            f"→ {cause_class}: {cause_msg}"
        )
        super().__init__(
            message,
            details={
                "method": method,
                "url": url,
                "env": self.env,
                "endpoint_key": self.endpoint_key,
                "cause": cause_class,
            },
        )

    def to_html(self) -> str:
        """Render this error as a self-contained HTML card for embedding into
        Robot Framework log.html or HTML reports. Multiline + colorized.

        Note: Uses ``html.escape`` on every interpolated value — safe to embed
        in templates that have ``autoescape=True``.
        """
        from html import escape as _esc
        cause_class = type(self.cause).__name__ if self.cause else "ApiTestError"
        cause_msg = str(self.cause) if self.cause else self.message
        # Pretty-print headers/body for visibility
        import json as _json
        try:
            headers_pretty = _json.dumps(self.request_headers, indent=2, ensure_ascii=False)
        except (TypeError, ValueError):
            headers_pretty = str(self.request_headers)
        try:
            body_pretty = _json.dumps(self.request_body, indent=2, ensure_ascii=False)
        except (TypeError, ValueError):
            body_pretty = str(self.request_body)
        return (
            '<div class="api-error-card" style="border-left:4px solid #dc2626;'
            'background:#fef2f2;padding:12px 16px;margin:8px 0;border-radius:6px;'
            'font-family:ui-monospace,monospace">'
            f'<div style="font-weight:600;color:#991b1b;margin-bottom:6px">'
            f'[FAIL] {_esc(cause_class)}</div>'
            f'<div style="margin-bottom:4px"><b>Method:</b> {_esc(self.method)} '
            f'<b>URL:</b> {_esc(self.url)}</div>'
            f'<div style="margin-bottom:4px"><b>Env:</b> {_esc(self.env)} | '
            f'<b>Endpoint:</b> {_esc(self.endpoint_key)}</div>'
            f'<div style="margin-bottom:4px"><b>Reason:</b> {_esc(cause_msg)}</div>'
            f'<details style="margin-top:6px"><summary style="cursor:pointer;'
            'color:#7f1d1d">Request Headers</summary>'
            f'<pre style="background:#fff;padding:8px;border-radius:4px;'
            f'overflow-x:auto;font-size:12px">{_esc(headers_pretty)}</pre></details>'
            f'<details><summary style="cursor:pointer;color:#7f1d1d">'
            'Request Body</summary>'
            f'<pre style="background:#fff;padding:8px;border-radius:4px;'
            f'overflow-x:auto;font-size:12px">{_esc(body_pretty)}</pre></details>'
            '</div>'
        )


# ---------------------------------------------------------------------------
# Centralized Thai Error Messages
# ---------------------------------------------------------------------------

class ErrorMessages:
    """ข้อความแจ้งข้อผิดพลาดภาษาไทย — ใช้เป็น constant ทั่วทั้ง library

    ใช้งาน::

        from robotframework_xlibrary_result.errors import ErrorMessages as EM

        raise FileOperationError(EM.FILE_NOT_FOUND.format(path="/tmp/test.html"))
    """

    # ─── ไฟล์ ───
    FILE_NOT_FOUND: str = "ไม่พบไฟล์: {path}"
    FILE_READ_FAILED: str = "อ่านไฟล์ล้มเหลว: {path}"
    FILE_WRITE_FAILED: str = "เขียนไฟล์ล้มเหลว: {path}"
    DIR_CREATE_FAILED: str = "สร้างโฟลเดอร์ล้มเหลว: {path}"

    # ─── ภาพ ───
    IMAGE_DECODE_ALL_FAILED: str = "ถอดรหัสภาพล้มเหลวจากทุก decoder (PIL/OpenCV/imageio): {source}"
    IMAGE_DOWNLOAD_FAILED: str = "ดาวน์โหลดภาพจาก URL ล้มเหลว: {url}"
    IMAGE_FILE_NOT_FOUND: str = "ไม่พบไฟล์ภาพ: {path}"
    IMAGE_ALL_BLACK: str = "ภาพที่ถอดรหัสได้เป็นสีดำทั้งหมด (ข้อมูลภาพไม่ถูกต้อง)"
    IMAGE_COMPARE_FAILED: str = "เปรียบเทียบภาพล้มเหลว: {error}"
    IMAGE_UNKNOWN_ALGORITHM: str = "ไม่รู้จักอัลกอริทึม '{algorithm}' — ใช้ได้: pixel, histogram, template, orb"
    IMAGE_SIZE_MISMATCH: str = "ขนาดภาพไม่ตรงกัน: {size1} vs {size2}"

    # ─── Screenshot ───
    SCREENSHOT_NO_DIR: str = "ไม่ได้ระบุโฟลเดอร์สำหรับบันทึก screenshot"
    SCREENSHOT_CAPTURE_FAILED: str = "จับภาพหน้าจอล้มเหลว: {error}"
    SCREENSHOT_NO_APPLICATION: str = "ไม่ได้ระบุ Current_Application สำหรับจับภาพหน้าจอ"
    SCREENSHOT_UNSUPPORTED_PLATFORM: str = "ไม่รองรับ platform สำหรับ Flutter: {platform}"

    # ─── HTML Report ───
    REPORT_GENERATE_FAILED: str = "สร้าง HTML report ล้มเหลว: {error}"
    REPORT_WRITE_FAILED: str = "เขียน HTML report ล้มเหลว (ลองแล้ว {attempts} ครั้ง): {path}"
    REPORT_READ_FAILED: str = "อ่าน HTML report ล้มเหลว: {path}"
    REPORT_NO_FILE_PATH: str = "ไม่ได้ระบุ path สำหรับ HTML report"

    # ─── Template ───
    TEMPLATE_RENDER_FAILED: str = "Render template ล้มเหลว: {template}"
    TEMPLATE_ASSET_NOT_FOUND: str = "ไม่พบ asset file: {filename}"

    # ─── Data Comparison ───
    DATA_INVALID_JSON: str = "ข้อมูล JSON ไม่ถูกต้อง: {error}"
    DATA_TYPE_MISMATCH: str = "ชนิดข้อมูลไม่ตรงกัน: คาดหวัง {expected} แต่ได้รับ {actual}"
    DATA_ACTUAL_NOT_DICT: str = "ข้อมูลจริง (actual) ต้องเป็น dictionary"
    DATA_EXPECTED_NOT_LIST_OF_DICT: str = "ข้อมูลคาดหวัง (expected) ต้องเป็น list ของ dictionary"
    DATA_KEY_NOT_FOUND: str = "ไม่พบ key '{key}' ในข้อมูลจริง (actual data)"
    DATA_NO_MATCH_FOUND: str = "ไม่พบข้อมูลที่ตรงกับ {key}='{value}'"
    DATA_VALIDATION_FAILED: str = "การตรวจสอบไม่ผ่าน: ไม่พบข้อมูลที่ตรงกัน"
    DATA_COMPARISON_TYPE_UNKNOWN: str = "ไม่รู้จักประเภทการเปรียบเทียบ: {comparison_type}"
    DATA_FIELD_MISMATCH: str = "ค่า {field} ไม่ตรงกัน: ได้รับ {actual} คาดหวัง {expected}"

    # ─── Schema Validation ───
    SCHEMA_JSONSCHEMA_NOT_INSTALLED: str = (
        "ไม่ได้ติดตั้ง jsonschema library — กรุณาติดตั้ง: pip install jsonschema"
    )
    SCHEMA_INVALID_JSON_DATA: str = "ข้อมูล JSON ไม่ถูกต้อง: {error}"
    SCHEMA_FILE_NOT_FOUND: str = "ไม่พบไฟล์ schema: {path}"
    SCHEMA_MUST_BE_DICT: str = "Schema ต้องเป็น dictionary หรือ path ไปยังไฟล์ JSON schema"
    SCHEMA_VALIDATION_FAILED: str = "การตรวจสอบ JSON Schema ล้มเหลว"

    # ─── API Logging ───
    API_LOG_FAILED: str = "บันทึก API log ล้มเหลว: {error}"
    API_FORMAT_FAILED: str = "จัดรูปแบบข้อมูล API ล้มเหลว: {error}"

    # ─── Step Logging ───
    STEP_LOG_FAILED: str = "บันทึก step ล้มเหลว: {error}"
    STEP_JSON_SERIALIZE_FAILED: str = "แปลง JSON สำหรับ step ล้มเหลว: {error}"

    # ─── General ───
    UNEXPECTED_ERROR: str = "เกิดข้อผิดพลาดที่ไม่คาดคิด: {error}"
    INVALID_PARAMETER: str = "พารามิเตอร์ไม่ถูกต้อง: {param} — {reason}"
