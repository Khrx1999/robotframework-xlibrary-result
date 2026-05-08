# -*- coding: utf-8 -*-
"""
modules/api_logger.py

ApiLogger — extracted from XLibraryResult.py (~lines 881–1165, 2710–2825).
Handles API request/response HTML step generation for Robot Framework
test reports.

All HTML step logging is delegated to a ``step_log_callback`` so this
class has zero dependency on XLibraryResult or any other report class.

Callback signature::

    step_log_callback(
        step_title: str,
        result: str,                   # "PASS" | "FAIL" | "INFO" | "WARNING"
        text: str = "",
        description: str = "",
        screenshot: bool = False,
        attachment_path = None,
        description_is_html: bool = False,
    ) -> str  # returns step_id

Usage::

    from robotframework_xlibrary_result.modules.api_logger import ApiLogger

    def my_logger(step_title, result, text="", **kwargs):
        ...

    al = ApiLogger(step_log_callback=my_logger)
    al.append_step_request(url, method, headers, body, "My Endpoint")
"""

from __future__ import annotations

import json
import re
import logging
from typing import Any, Callable, Optional
from xml.dom import minidom

from robot.api.deco import keyword  # pyright: ignore[reportMissingImports]  # pyright: ignore[reportMissingImports]

from ..errors import ErrorMessages as EM, ApiLoggingError
from ..filters import render_json_viewer
from ..utils.formatters import escape_html
from ..utils.serializers import convert_number_markers

__all__ = ["ApiLogger"]

logger = logging.getLogger(__name__)


class ApiLogger:
    """
    Encapsulates API request/response logging logic previously embedded in
    XLibraryResult.

    All step persistence is delegated to the ``step_log_callback``.
    """

    def __init__(self, step_log_callback: Callable[..., str] | None = None) -> None:
        """
        Args:
            step_log_callback: Callable that persists a step to the HTML
                report.  Must accept ``(step_title, result, text, **kwargs)``
                and return a step_id string.  When *None* a no-op stub is
                used (useful for unit-testing).
        """
        self._step_log = step_log_callback or self._noop_step_log
        self.last_fail_step_id: str | None = None
        self._tab_counter: int = 0

    # ------------------------------------------------------------------
    # Public keyword methods
    # ------------------------------------------------------------------

    @keyword("APPEND STEP REQUEST HTML RESULT")
    def append_step_request(
        self,
        url: str,
        method: str,
        headers: dict[str, Any] | None,
        body: dict[str, Any] | list | None,
        endpoint_name: str,
        api_config: dict[str, Any] | None = None,
        endpoint_key: str | None = None,
        mask_sensitive: bool = False,
    ) -> str:
        """
        Log API Request details to the HTML Report as a step.

        Args:
            url: Request URL.
            method: HTTP method (GET, POST, PUT, DELETE, etc.)
            headers: Request headers dict.
            body: Request body/payload dict.
            endpoint_name: Display name of the API endpoint.
            api_config: Full API configuration dict (optional, used to
                extract authentication type for display).
            endpoint_key: Endpoint key to look up in api_config (optional).
            mask_sensitive: Whether to mask sensitive header values
                (default: False).

        Returns:
            step_id: The ID of the created step.
        """
        auth_type = self._get_auth_type(api_config, endpoint_key)

        # Optionally mask sensitive headers
        display_headers = self._mask_sensitive_headers_for_display(headers) if mask_sensitive else headers

        # Convert :number markers to actual numbers for display
        display_body = convert_number_markers(body) if body else {}

        # Format as JSON strings
        try:
            headers_json = json.dumps(display_headers, indent=4, ensure_ascii=False, default=str) if display_headers else "{}"
        except (TypeError, ValueError):
            headers_json = str(display_headers)

        try:
            body_json = json.dumps(display_body, indent=4, ensure_ascii=False, default=str) if display_body else "{}"
        except (TypeError, ValueError):
            body_json = str(display_body)

        # Build tab-based description
        self._tab_counter += 1
        tid = f"arq{self._tab_counter}"
        headers_viewer = render_json_viewer(headers_json, title="Request Headers")
        body_viewer = render_json_viewer(body_json, title="Request Body")
        curl_command = self._build_curl_command(url, method, headers, body, mask_sensitive=mask_sensitive)
        description_html = (
            f'<div class="atabs">'
            f'<button class="atab active" onclick="swTab(this,\'atc-hdr-{tid}\')">Headers</button>'
            f'<button class="atab" onclick="swTab(this,\'atc-bdy-{tid}\')">Body</button>'
            f'<button class="atab" onclick="swTab(this,\'atc-curl-{tid}\')">cURL</button>'
            f'</div>'
            f'<div id="atc-hdr-{tid}" class="atab-c active">{headers_viewer}</div>'
            f'<div id="atc-bdy-{tid}" class="atab-c">{body_viewer}</div>'
            f'<div id="atc-curl-{tid}" class="atab-c">'
            f'<pre class="curl-block"><code>{escape_html(curl_command)}</code></pre>'
            f'</div>'
        )

        # Build text with request info
        text_lines = [
            f"Request URL: {url}",
            f"Method: {method}",
        ]
        if auth_type:
            text_lines.append(f"Authentication: {auth_type}")
        text = "<br>".join(text_lines)

        step_id = self._step_log(
            f'API Request for "{endpoint_name}"',
            "PASS",
            text=text,
            description=description_html,
            description_is_html=True,
            step_type="api",
            http_method=method.upper(),
            preview_text=f"{method.upper()} {url}",
        )
        return step_id

    def log_api_result(
        self,
        url: str,
        method: str,
        req_headers: dict[str, Any] | None,
        req_body: dict[str, Any] | None,
        response: Any,
        status_code: int | str,
        duration: str,
        start_time: str,
        end_time: str,
        endpoint_name: str,
        api_config: dict[str, Any] | None = None,
        endpoint_key: str | None = None,
        mask_sensitive: bool = False,
    ) -> str:
        """
        Log complete API Request + Response as a Card Style step in the HTML
        Report.

        Combines request and response into one step with:
        - Header card: method, URL, status badge, duration
        - Request section: headers and body
        - Response section: formatted JSON response

        Args:
            url: Request URL.
            method: HTTP method.
            req_headers: Request headers dict.
            req_body: Request body/payload dict.
            response: Response data (dict, list, or string).
            status_code: HTTP status code.
            duration: Request duration string (e.g. ``"0.228 seconds"``).
            start_time: Request start time label.
            end_time: Request end time label.
            endpoint_name: Display name of the API endpoint.
            api_config: Full API configuration dict (optional).
            endpoint_key: Endpoint key (optional).
            mask_sensitive: Whether to mask sensitive header values
                (default: False).

        Returns:
            step_id: The ID of the created step.
        """
        auth_type = self._get_auth_type(api_config, endpoint_key)

        # Prepare display data
        display_headers = self._mask_sensitive_headers_for_display(req_headers) if mask_sensitive else req_headers
        display_body = convert_number_markers(req_body) if req_body else {}

        # Format as JSON strings
        try:
            headers_json = json.dumps(display_headers, indent=2, ensure_ascii=False, default=str) if display_headers else "{}"
        except (TypeError, ValueError):
            headers_json = str(display_headers)

        try:
            body_json = json.dumps(display_body, indent=2, ensure_ascii=False, default=str) if display_body else "{}"
        except (TypeError, ValueError):
            body_json = str(display_body)

        try:
            if isinstance(response, (dict, list)):
                response_json = json.dumps(response, indent=2, ensure_ascii=False, default=str)
            else:
                response_json = str(response)
        except (TypeError, ValueError):
            response_json = str(response)

        # Determine step result status from HTTP status code
        status_int = int(status_code) if str(status_code).isdigit() else 0
        if 200 <= status_int < 300:
            result_status = "PASS"
        elif 300 <= status_int < 400:
            result_status = "WARNING"   # redirect — may be unexpected
        elif 400 <= status_int < 500:
            result_status = "WARNING"   # client error
        elif status_int >= 500:
            result_status = "FAIL"
        else:
            result_status = "INFO"

        curl_command = self._build_curl_command(url, method, req_headers, req_body, mask_sensitive=mask_sensitive)

        api_data = {
            "url": url,
            "method": method.upper(),
            "http_status_code": status_code,
            "duration": duration,
            "start_time": start_time,
            "end_time": end_time,
            "auth_type": auth_type,
            "req_headers_json": headers_json,
            "req_body_json": body_json,
            "response_json": response_json,
            "curl_command": curl_command,
        }

        step_id = self._step_log(
            f'API Call: "{endpoint_name}"',
            result_status,
            text=f"{method.upper()} {url}",
            step_type="api",
            http_status_code=status_code,
            http_method=method.upper(),
            preview_text=f"{method.upper()} {url}",
            api_data=api_data,
        )
        return step_id

    def append_request_response_step(
        self,
        step_title: str,
        result: str,
        text: str = "",
        request_data: Any = None,
        response_data: Any = None,
        format_type: str = "json",
        actual_data_from: str | None = None,
        expected_data_from: str | None = None,
        description_is_html: bool = False,
        http_method: str | None = None,
        http_status_code: str | int | None = None,
        url: str | None = None,
    ) -> str:
        """
        Append a combined request + response step to the HTML report.

        Args:
            step_title: Title shown in the step header.
            result: Step result status ("PASS", "FAIL", "INFO", "WARNING").
            text: Short summary text for the step.
            request_data: Request payload (dict, list, or str).
            response_data: Response payload (dict, list, or str).
            format_type: Display format — ``"json"`` (default) or ``"xml"``.
            actual_data_from: Optional label for the request data source.
            expected_data_from: Optional label for the response data source.
            description_is_html: Whether ``text`` contains raw HTML
                (default: False).

        Returns:
            step_id: The ID of the created step.
        """
        processed_text = text.replace("<br>", "\n")
        formatted_text = processed_text.replace("\n", "<br>")

        # Convert :number markers for display
        display_request_data = convert_number_markers(request_data) if request_data else request_data
        request_html = self._format_data_description(display_request_data, json_type="request", format_type=format_type)

        if isinstance(response_data, dict) and self._extract_xml_from_json(response_data):
            response_format = "xml"
        else:
            response_format = format_type
        response_html = self._format_data_description(response_data, json_type="response", format_type=response_format)

        self._tab_counter += 1
        tid = f"arr{self._tab_counter}"
        req_label = f"Request{f' ({actual_data_from})' if actual_data_from else ''}"
        res_label = f"Response{f' ({expected_data_from})' if expected_data_from else ''}"
        description_html = (
            f'<div class="atabs">'
            f'<button class="atab active" onclick="swTab(this,\'atc-rq-{tid}\')">{escape_html(req_label)}</button>'
            f'<button class="atab" onclick="swTab(this,\'atc-rs-{tid}\')">{escape_html(res_label)}</button>'
            f'</div>'
            f'<div id="atc-rq-{tid}" class="atab-c active">{request_html}</div>'
            f'<div id="atc-rs-{tid}" class="atab-c">{response_html}</div>'
        )

        extra: dict[str, Any] = {}
        if http_method:
            extra["http_method"] = http_method.upper()
            extra["step_type"] = "api"
        if http_status_code is not None:
            extra["http_status_code"] = http_status_code
        if http_method and url:
            extra["preview_text"] = f"{http_method.upper()} {url}"

        step_id = self._step_log(
            step_title,
            result,
            text=formatted_text,
            description=description_html,
            description_is_html=True,
            **extra,
        )

        if result.upper() == "FAIL":
            self.last_fail_step_id = step_id

        return step_id

    # ------------------------------------------------------------------
    # Private: auth type extraction
    # ------------------------------------------------------------------

    def _get_auth_type(self, api_config: dict | None, endpoint_key: str | None) -> str:
        """Extract authentication type string from api_config for a given endpoint.

        Args:
            api_config:   Full API configuration dict (may be None).
            endpoint_key: Key to look up inside ``api_config["api_endpoints"]``.

        Returns:
            str: Auth type string (e.g. ``"Bearer"``), or empty string if not found.
        """
        if not api_config or not endpoint_key:
            return ""
        try:
            return (
                api_config
                .get("api_endpoints", {})
                .get(endpoint_key, {})
                .get("authentication", {})
                .get("type", "")
            )
        except (AttributeError, TypeError):
            return ""

    # ------------------------------------------------------------------
    # Private: header masking
    # ------------------------------------------------------------------

    def _mask_sensitive_headers_for_display(self, headers: dict[str, Any] | None) -> dict[str, Any] | None:
        """
        Mask sensitive values in headers for safe display in HTML report.

        Sensitive keys (case-insensitive): authorization, x-token, x-api-key,
        api-key, token, secret, password, cookie.

        Args:
            headers: Original headers dict.

        Returns:
            dict: Headers with sensitive values masked.  Non-dict input is
            returned unchanged.
        """
        if not headers or not isinstance(headers, dict):
            return headers

        masked: dict[str, Any] = {}
        sensitive_keys = [
            "authorization", "x-token", "x-api-key", "api-key",
            "token", "secret", "password", "cookie",
        ]

        for key, value in headers.items():
            key_lower = key.lower()
            if any(sensitive in key_lower for sensitive in sensitive_keys):
                if isinstance(value, str) and len(value) > 8:
                    # Show first 4 and last 4 characters
                    masked[key] = f"{value[:4]}{'*' * (len(value) - 8)}{value[-4:]}"
                else:
                    masked[key] = "****"
            else:
                masked[key] = value

        return masked

    # ------------------------------------------------------------------
    # Private: data formatting
    # ------------------------------------------------------------------

    def _format_data_description(self, data: Any, json_type: str = "request", format_type: str = "json") -> str:
        """
        Format request or response data as an HTML code block.

        Handles JSON dicts/lists, XML strings, and plain text.  If the data
        contains a nested XML string it is extracted and pretty-printed.

        Args:
            data: Data to format (dict, list, str, or None).
            json_type: ``"request"`` or ``"response"`` — currently unused but
                kept for forward compatibility.
            format_type: ``"json"`` (default) or ``"xml"``.

        Returns:
            str: HTML ``<pre><code>`` block containing the formatted data.
        """
        if isinstance(data, dict) and "content" in data:
            data = data["content"]

        if isinstance(data, dict):
            extracted_xml = self._extract_xml_from_json(data)
            if extracted_xml:
                data = extracted_xml
                format_type = "xml"

        if isinstance(data, (dict, list)) and format_type.lower() == "json":
            return str(render_json_viewer(data))

        if isinstance(data, str) and (data.startswith("<") or re.match(r"^<\?xml", data, re.IGNORECASE)):
            if format_type.lower() == "xml":
                try:
                    parsed = minidom.parseString(data)
                    pretty_xml = parsed.toprettyxml(indent="    ")
                    compact_xml = "\n".join(line for line in pretty_xml.splitlines() if line.strip())
                    return (
                        '<pre class="limited-json-request language-xml" tabindex="0">'
                        f'<code class="language-xml">{escape_html(compact_xml)}</code>'
                        "</pre>"
                    )
                except Exception as exc:
                    return (
                        '<pre class="limited-json-request language-xml" tabindex="0">'
                        f'<code class="language-xml text-red-500">{escape_html(EM.API_FORMAT_FAILED.format(error=str(exc)))}</code>'
                        "</pre>"
                    )

        if data is None or (isinstance(data, str) and not data.strip()):
            return (
                '<pre class="limited-json-request language-json" tabindex="0">'
                "<code class=\"language-json\">(Empty)</code>"
                "</pre>"
            )

        return (
            '<pre class="limited-json-request" tabindex="0">'
            f"<code>{escape_html(str(data))}</code>"
            "</pre>"
        )

    def _extract_xml_from_json(self, data: dict[str, Any]) -> str | None:
        """
        Recursively search a dict for a string value that looks like XML.

        Returns the first XML string found, or None if none is present.

        Args:
            data: Dict to search.

        Returns:
            str | None: XML string if found, otherwise None.
        """
        if isinstance(data, dict):
            for key, value in data.items():
                if isinstance(value, str) and (
                    value.startswith("<") or re.match(r"^<\?xml", value, re.IGNORECASE)
                ):
                    return value
                elif isinstance(value, dict):
                    extracted = self._extract_xml_from_json(value)
                    if extracted:
                        return extracted
        return None

    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    # Private: curl command builder (v2 report)
    # ------------------------------------------------------------------

    def _build_curl_command(
        self,
        url: str,
        method: str,
        headers: dict[str, Any] | None,
        body: dict[str, Any] | None,
        mask_sensitive: bool = False,
    ) -> str:
        """Generate a cURL command string for display in the HTML report.

        Sensitive header values are masked when *mask_sensitive* is True.
        """
        display_headers = self._mask_sensitive_headers_for_display(headers) if mask_sensitive else (headers or {})
        lines = [f"curl -X {method.upper()} \\", f"  '{url}'"]
        for key, val in (display_headers or {}).items():
            lines.append(f"  -H '{escape_html(key)}: {escape_html(str(val))}'")
        if body:
            try:
                body_str = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
                lines.append(f"  -d '{body_str}'")
            except (TypeError, ValueError):
                pass
        return " \\\n".join(lines)

    # ------------------------------------------------------------------
    # Private: stub
    # ------------------------------------------------------------------

    @staticmethod
    def _noop_step_log(step_title: str, result: str, text: str = "", **kwargs: Any) -> str:
        """No-op callback used when no step_log_callback is provided."""
        logger.debug(f"[noop_step_log] {result} | {step_title} | {text}")
        return f"noop-{step_title}"
