# -*- coding: utf-8 -*-
"""
modules/step_logger.py
----------------------
StepLogger — manages per-step state, screenshot capture, and attachment handling
extracted from XLibraryResult.py.

Public keywords (Robot Framework):
    APPEND STEP TO HTML RESULT
    Capture Screenshot
    SET CURRENT TEST CASE ID
    ANALYZE REPORT ON TEST RESULT
    Generate Execution Results From Steps
"""

from __future__ import annotations

import os
import json
import logging
import time

from typing import Any

from robot.api.deco import keyword  # pyright: ignore[reportMissingImports]

from ..filters import render_json_viewer
from ..utils.formatters import escape_html
from ..utils.serializers import safe_json_dumps
from ..errors import ErrorMessages as EM, ScreenshotError, StepLoggingError, FileOperationError

__all__ = ["StepLogger"]


class StepLogger:
    """
    Manages step list, current test case tracking, screenshot capture,
    and attachment link generation.

    Acts as the central state holder for ``XLibraryResult``.  All step data
    is stored in ``self.steps`` (a flat list of step dicts) keyed by
    ``test_case_id``.
    """

    def __init__(self) -> None:
        self.logger = logging.getLogger(self.__class__.__name__)
        self.start_time = time.time()
        self.last_step_end_time = self.start_time
        self.steps: list[dict[str, Any]] = []
        self.step_counter: int = 1
        self.report_file_path: str = ""
        self.last_fail_step_id: str | None = None
        self.current_test_case_id: str | None = None
        # v2 phase / group state
        self._current_phase: str | None = None
        self._current_group: str | None = None
        # Tracks captured screenshots per test case for deferred badge rendering.
        # Schema: {tc_id: [{path, n, status, test_dir}, ...]}
        # Populated in _handle_screenshot, drained in finalize_step_badges.
        self._step_paths_by_tc: dict[str, list[dict]] = {}

    # ------------------------------------------------------------------ #
    #  Public Robot Framework keywords                                     #
    # ------------------------------------------------------------------ #

    @keyword("APPEND STEP TO HTML RESULT")
    def append_step_to_list(
        self,
        step_title: str,
        result: str,
        text: str | None = None,
        description: str | dict | list | None = None,
        test_dir: str | None = None,
        screenshot: bool = False,
        attachment_path: str | None = None,
        description_is_html: bool = False,
        step_type: str | None = None,
        http_status_code: int | str | None = None,
        http_method: str | None = None,
        diff_data: dict | None = None,
        schema_data: dict | None = None,
        api_data: dict | None = None,
        preview_text: str | None = None,
    ) -> str:
        """
        Append a single test step to the internal step list.

        Screenshots are captured via PIL ``ImageGrab`` when ``screenshot=True``;
        if a file with the expected step name already exists it is re-used
        instead of capturing a new one.

        Optional fields used by HTML templates:
            step_type:          Category hint for template rendering.
                                One of: "info", "api", "compare", "schema", "image",
                                "log_text", "log_dict", "log_html".
            http_status_code:   HTTP status code to display inline in step header.
            http_method:        HTTP method badge (GET/POST/PUT/etc.).
            api_data:           Structured API call dict produced by ApiLogger.
            preview_text:       Short preview shown in step header.

        diff_data / schema_data are accepted for caller compatibility but not
        stored — their content is pre-rendered into ``description`` HTML.

        Returns:
            str: step_id (e.g. "TC_01-step-3")
        """
        if test_dir and not os.path.exists(test_dir):
            os.makedirs(test_dir, exist_ok=True)

        current_time = time.time()
        step_duration = current_time - self.last_step_end_time
        self.last_step_end_time = current_time

        screenshot_path, screenshot_html = self._handle_screenshot(
            screenshot, test_dir, step_title=step_title, status=result
        )

        attachment_html = self._handle_attachment(attachment_path)

        is_json = False
        json_formatted = None
        if not description_is_html and description:
            if isinstance(description, (dict, list)):
                try:
                    json_formatted = json.dumps(description, indent=4, ensure_ascii=False, default=str)
                    is_json = True
                except TypeError as e:
                    logging.error(EM.STEP_JSON_SERIALIZE_FAILED.format(error=e))
                    json_formatted = str(description)
            else:
                try:
                    parsed_json = json.loads(description)
                    json_formatted = json.dumps(parsed_json, indent=4, ensure_ascii=False, default=str)
                    is_json = True
                except json.JSONDecodeError:
                    is_json = False

        # Keep the raw JSON string for the JSON viewer's <script> tag
        json_raw = json_formatted if is_json else None

        root_cause = (
            self._detect_root_cause(http_status_code, text)
            if result.upper() == "FAIL" else None
        )

        step_id = f"{self.current_test_case_id}-s{self.step_counter}"
        step_data = {
            "step_id": step_id,
            "test_case_id": self.current_test_case_id,
            "step_number": self.step_counter,
            "step_title": step_title,
            "duration": step_duration,
            "result": result,
            "text": text,
            "description": description,
            "description_is_html": description_is_html,
            "is_json": is_json,
            "json_formatted": json_formatted,
            "json_raw": json_raw,
            "screenshot_html": screenshot_html,
            "attachment_html": attachment_html,
            "step_type": step_type,
            "http_status_code": http_status_code,
            "http_method": http_method,
            "api_data": api_data,
            "step_group": self._current_group,
            "root_cause": root_cause,
            "preview_text": preview_text,
            "phase": self._current_phase,
            # Relative duration bar width (0–60 px); populated by HtmlGenerator after all steps collected.
            "dur_bar_width": 0,
        }

        if result.upper() == "FAIL":
            self.last_fail_step_id = step_id

        self.steps.append(step_data)
        self.step_counter += 1

        return step_data["step_id"]

    @keyword("Capture Screenshot")
    def capture_screenshot(
        self,
        test_dir: str | None,
        description: str = "Screenshot captured",
        mode: str = "desktop",
        Current_Application: Any = None,
    ) -> tuple[str | None, str]:
        """
        Capture a screenshot and return (path, html_snippet).

        mode='mobile'  — platform-specific capture (ADB / xcrun / Flutter).
        mode='desktop' — PIL ImageGrab fallback.

        Robot Framework integration: uses ``BuiltIn().get_variable_value``
        to detect the platform when ``Current_Application`` is provided.
        """
        screenshot_path: str | None = None
        screenshot_html: str = ""
        mode = mode.lower() if mode else "desktop"

        if mode == "mobile":
            try:
                if not test_dir:
                    return None, f"<p class='text-red-500'>{EM.SCREENSHOT_NO_DIR}</p>"

                screenshot_dir = os.path.normpath(os.path.join(test_dir, "Screenshots"))
                os.makedirs(screenshot_dir, exist_ok=True)
                screenshot_path = os.path.normpath(
                    os.path.join(screenshot_dir, f"step_{self.step_counter}.png")
                )

                import subprocess
                try:
                    if (
                        Current_Application
                        and hasattr(Current_Application, "desired_capabilities")
                        and Current_Application.desired_capabilities.get(
                            "platformName", ""
                        ).lower()
                        == "android"
                    ):
                        subprocess.run(
                            ["adb", "shell", "screencap", "-p", "/sdcard/screen.png"],
                            check=True,
                        )
                        subprocess.run(
                            ["adb", "pull", "/sdcard/screen.png", screenshot_path],
                            check=True,
                        )
                        logging.info(
                            f"Mobile screenshot captured via ADB at: {screenshot_path}"
                        )
                    elif (
                        Current_Application
                        and hasattr(Current_Application, "desired_capabilities")
                        and Current_Application.desired_capabilities.get(
                            "platformName", ""
                        ).lower()
                        == "ios"
                    ):
                        device_udid = Current_Application.desired_capabilities.get(
                            "udid", "booted"
                        )
                        subprocess.run(
                            [
                                "xcrun",
                                "simctl",
                                "io",
                                device_udid,
                                "screenshot",
                                screenshot_path,
                            ],
                            check=True,
                        )
                        logging.info(
                            f"iOS screenshot captured via xcrun simctl at: {screenshot_path}"
                        )
                    elif Current_Application:
                        automation_name = Current_Application.desired_capabilities.get(
                            "automationName", ""
                        ).lower()
                        if "flutter" in automation_name:
                            try:
                                from robot.libraries.BuiltIn import BuiltIn  # pyright: ignore[reportMissingImports]
                                builtin = BuiltIn()
                                flutter_lib = builtin.get_library_instance(
                                    "AppiumFlutterLibrary"
                                )
                                if flutter_lib and hasattr(flutter_lib, "capture_screenshot"):
                                    flutter_lib.capture_screenshot(screenshot_path)
                                    logging.info(
                                        f"Flutter screenshot captured at: {screenshot_path}"
                                    )
                                else:
                                    raise Exception("AppiumFlutterLibrary not available")
                            except Exception:
                                platform = Current_Application.desired_capabilities.get(
                                    "platformName", ""
                                ).lower()
                                if platform == "ios":
                                    device_udid = (
                                        Current_Application.desired_capabilities.get(
                                            "udid", "booted"
                                        )
                                    )
                                    subprocess.run(
                                        [
                                            "xcrun",
                                            "simctl",
                                            "io",
                                            device_udid,
                                            "screenshot",
                                            screenshot_path,
                                        ],
                                        check=True,
                                    )
                                    logging.info(
                                        f"iOS Flutter screenshot via simctl at: {screenshot_path}"
                                    )
                                elif platform == "android":
                                    subprocess.run(
                                        [
                                            "adb",
                                            "shell",
                                            "screencap",
                                            "-p",
                                            "/sdcard/screen.png",
                                        ],
                                        check=True,
                                    )
                                    subprocess.run(
                                        [
                                            "adb",
                                            "pull",
                                            "/sdcard/screen.png",
                                            screenshot_path,
                                        ],
                                        check=True,
                                    )
                                    logging.info(
                                        f"Android Flutter screenshot via ADB at: {screenshot_path}"
                                    )
                                else:
                                    raise Exception(
                                        EM.SCREENSHOT_UNSUPPORTED_PLATFORM.format(platform=platform)
                                    )
                        else:
                            try:
                                contexts = Current_Application.contexts
                                native_context = None
                                for context in contexts:
                                    if "NATIVE" in context.upper():
                                        native_context = context
                                        break

                                if native_context:
                                    current_context = Current_Application.current_context
                                    Current_Application.switch_to.context(native_context)
                                    png_data = Current_Application.get_screenshot_as_png()
                                    Current_Application.switch_to.context(current_context)
                                    with open(screenshot_path, "wb") as f:
                                        f.write(png_data)
                                    logging.info(
                                        f"Mobile screenshot saved via native context at: {screenshot_path}"
                                    )
                                else:
                                    raise Exception("No native context available")
                            except Exception:
                                png_data = Current_Application.get_screenshot_as_png()
                                with open(screenshot_path, "wb") as f:
                                    f.write(png_data)
                                logging.info(
                                    f"Mobile screenshot saved via direct PNG at: {screenshot_path}"
                                )
                    else:
                        logging.warning(EM.SCREENSHOT_NO_APPLICATION)
                        return None, f"<p class='text-red-500'>{EM.SCREENSHOT_NO_APPLICATION}</p>"

                    relative_path = os.path.relpath(
                        screenshot_path,
                        os.path.dirname(self.report_file_path) or os.getcwd(),
                    )
                    screenshot_html = f"""
                        <p class="font-semibold mt-4">{description}</p>
                        <img src="{relative_path}"
                            alt="Mobile Screenshot"
                            style="max-width:100%;max-height:280px;object-fit:contain;border:1px solid var(--border);border-radius:var(--radius);cursor:zoom-in;display:block;margin-top:0.5rem;transition:opacity .15s" onclick="openImageModal(this.src)" title="คลิกเพื่อขยาย" />
                    """
                except Exception as e:
                    logging.error(
                        f"Failed to capture mobile screenshot with alternative methods: {e}"
                    )
                    import traceback
                    logging.error(f"Traceback: {traceback.format_exc()}")

                    try:
                        from robot.libraries.BuiltIn import BuiltIn  # pyright: ignore[reportMissingImports]
                        builtin = BuiltIn()
                        flutter_lib = builtin.get_library_instance("AppiumFlutterLibrary")
                        if flutter_lib:
                            flutter_lib.capture_screenshot(screenshot_path)
                            logging.info(
                                f"Screenshot captured via AppiumFlutterLibrary at: {screenshot_path}"
                            )
                            relative_path = os.path.relpath(
                                screenshot_path,
                                os.path.dirname(self.report_file_path) or os.getcwd(),
                            )
                            screenshot_html = f"""
                                <p class="font-semibold mt-4">{description}</p>
                                <img src="{relative_path}"
                                    alt="Mobile Screenshot"
                                    style="max-width:100%;max-height:280px;object-fit:contain;border:1px solid var(--border);border-radius:var(--radius);cursor:zoom-in;display:block;margin-top:0.5rem;transition:opacity .15s" onclick="openImageModal(this.src)" title="คลิกเพื่อขยาย" />
                            """
                        else:
                            screenshot_html = (
                                f"<p class='text-red-500'>Unable to capture screenshot. Error: {e}</p>"
                            )
                    except Exception as flutter_e:
                        logging.error(f"Flutter library screenshot also failed: {flutter_e}")
                        screenshot_html = (
                            f"<p class='text-red-500'>Unable to capture screenshot. Flutter Error: {flutter_e}</p>"
                        )
            except Exception as outer_e:
                logging.error(f"Outer exception in screenshot capture: {outer_e}")
                import traceback
                logging.error(f"Traceback: {traceback.format_exc()}")
                screenshot_html = f"<p class='text-red-500'>Error in screenshot process: {outer_e}</p>"
        else:
            # Desktop screenshot logic
            if test_dir:
                try:
                    screenshot_dir = os.path.join(test_dir, "Screenshots")
                    os.makedirs(screenshot_dir, exist_ok=True)
                    screenshot_path = os.path.join(
                        screenshot_dir, f"step_{self.step_counter}.png"
                    )
                    captured_via_browser = False

                    # Try Browser library (Playwright) first — captures the actual
                    # browser viewport, independent of which monitor the browser
                    # is displayed on (fixes multi-monitor screenshot bug).
                    try:
                        from robot.libraries.BuiltIn import BuiltIn  # pyright: ignore[reportMissingImports]
                        builtin = BuiltIn()
                        browser_lib = builtin.get_library_instance("Browser")
                        if browser_lib is None:
                            logging.warning(
                                "[Screenshot] Browser library not loaded — falling back to desktop capture"
                            )
                        else:
                            logging.info(f"[Screenshot] Browser library found, calling take_screenshot(filename={screenshot_path})")
                            result_path = browser_lib.take_screenshot(
                                filename=screenshot_path,
                                fullPage=False,
                                log_screenshot=False,
                            )
                            logging.info(f"[Screenshot] Browser library returned: {result_path}")

                            # Verify file actually exists at expected path
                            if os.path.exists(screenshot_path):
                                captured_via_browser = True
                                logging.info(f"[Screenshot] ✓ Captured via Browser library at: {screenshot_path}")
                            elif result_path and os.path.exists(str(result_path)):
                                # Browser library saved to different path — copy to expected location
                                import shutil
                                shutil.copy(str(result_path), screenshot_path)
                                captured_via_browser = True
                                logging.info(
                                    f"[Screenshot] ✓ Copied from Browser library output: {result_path} → {screenshot_path}"
                                )
                            else:
                                logging.warning(
                                    f"[Screenshot] Browser library returned but file not found — "
                                    f"expected: {screenshot_path}, returned: {result_path}"
                                )
                    except Exception as browser_err:
                        logging.warning(
                            f"[Screenshot] Browser library capture failed, falling back to desktop: {browser_err}"
                        )
                        import traceback
                        logging.warning(f"[Screenshot] Traceback: {traceback.format_exc()}")

                    # Fallback: desktop capture for non-browser tests (API-only, mobile, etc.)
                    if not captured_via_browser:
                        import sys
                        if sys.platform == "darwin":
                            import subprocess
                            subprocess.run(["screencapture", "-x", screenshot_path], check=True)
                        else:
                            from PIL import ImageGrab
                            ImageGrab.grab().save(screenshot_path)
                        logging.info(f"[Screenshot] Captured via desktop capture (fallback) at: {screenshot_path}")
                    relative_path = os.path.relpath(
                        screenshot_path, os.path.dirname(self.report_file_path)
                    )
                    logging.info(f"Relative path for HTML: {relative_path}")
                    screenshot_html = f"""
                        <p class="font-semibold mt-4">{description}</p>
                        <img src="{relative_path}"
                            alt="Step Screenshot"
                            style="max-width:100%;max-height:280px;object-fit:contain;border:1px solid var(--border);border-radius:var(--radius);cursor:zoom-in;display:block;margin-top:0.5rem;transition:opacity .15s" onclick="openImageModal(this.src)" title="คลิกเพื่อขยาย" />
                    """
                except Exception as e:
                    logging.error(EM.SCREENSHOT_CAPTURE_FAILED.format(error=e))
                    description += f"\n(Note: Failed to capture screenshot due to error: {e})"
            else:
                return None, ""

        # Apply annotations (TextOverlay + StepBadge) after successful capture.
        # Same helper used by _handle_screenshot — config-driven, fail-safe.
        if screenshot_path and os.path.exists(screenshot_path):
            self._apply_annotations(
                screenshot_path,
                step_title=description,
                status="INFO",
                test_dir=test_dir,
            )

        return screenshot_path, screenshot_html

    @keyword("SET CURRENT TEST CASE ID")
    def set_current_test_case_id(self, test_case_id: str) -> None:
        """
        Set the active test case ID.

        Resets step_counter, last_fail_step_id, last_step_end_time, and all
        per-TC state (_current_group, _current_phase) whenever
        the ID changes (i.e. when a new test case begins).

        Also finalizes step badges for the test case that just ended — at this
        point the total step count is known, so badges with "N/total" can be
        rendered onto each captured screenshot.
        """
        if self.current_test_case_id != test_case_id:
            # Finalize the previous test case's screenshots before resetting state
            if self.current_test_case_id:
                self._finalize_test_case_badges(self.current_test_case_id)

            self.step_counter = 1
            self.last_fail_step_id = None
            self.current_test_case_id = test_case_id
            # Reset per-TC state so the new TC starts clean
            self._current_group = None
            self._current_phase = None
            self.last_step_end_time = time.time()  # prevent duration bleed from prev TC

    @keyword("APPEND STEP TITLE")
    def begin_phase(self, phase: str) -> None:
        """Set the current phase title shown as a section divider in the HTML report.

        Also closes any open sub-title group — steps after APPEND STEP TITLE
        belong to no group unless a new APPEND STEP SUB TITLE is called.

        Args:
            phase: Section label, e.g. ``'setup'``, ``'execution'``, ``'teardown'``.
        """
        self._current_phase = phase.lower()
        self._current_group = None

    @keyword("APPEND STEP SUB TITLE")
    def begin_step_group(self, group_name: str) -> None:
        """Set a sub-title label for subsequent steps in the HTML report.

        Calling APPEND STEP SUB TITLE again auto-closes the previous sub-title.
        END STEP GROUP is optional — only needed when you want ungrouped steps
        within the same section without starting a new sub-title.

        Args:
            group_name: Sub-title label, e.g. ``"API Call"``, ``"Validation"``.
        """
        self._current_group = group_name

    @keyword("ANALYZE REPORT ON TEST RESULT")
    def analyze_test_result(
        self,
        test_case: dict[str, Any],
        status_execute: tuple[str, str],
        execution_results: list[dict[str, Any]],
    ) -> None:
        """
        Record the outcome of a test case into *execution_results*.

        If the test failed and no fail step was previously recorded, a new
        error step is created automatically.
        """
        status, error_message = status_execute

        test_case_id = test_case.get("TEST_CASE_ID", "N/A")
        duration = self._calculate_test_case_duration(test_case_id)

        result_data = self._create_result_data(test_case, status, error_message, duration)
        self.set_current_test_case_id(test_case["TEST_CASE_ID"])
        if status.upper() != "PASS":
            if self.last_fail_step_id:
                step_id = self.last_fail_step_id
            else:
                step_id = self.append_step_to_list(
                    step_title=f"Error in Test Case: {test_case.get('TEST_CASE_ID', 'Unknown ID')}",
                    result=status,
                    text=error_message or f"Execution Status: {status.upper()}",
                    description=None,
                )
                self.last_fail_step_id = step_id
            result_data["step_id"] = step_id
        execution_results.append(result_data)

    @keyword("Generate Execution Results From Steps")
    def generate_execution_results_from_steps(self, test_data: dict[str, Any]) -> list[dict[str, Any]]:
        """
        Build an *execution_results* list from the accumulated steps.

        Iterates over ``test_data["TEST_CASES"]`` and computes pass/fail
        status from ``self.steps``, including per-test-case timing.

        Returns:
            list[dict]: Each dict contains test_case, description, step,
                        status, error_message, step_id, time.
        """
        test_case_map: dict[str, list[dict[str, Any]]] = {}
        for step in self.steps:
            tc_id = step.get("test_case_id", None)
            if not tc_id:
                tc_id = "Unknown"
            if tc_id not in test_case_map:
                test_case_map[tc_id] = []
            test_case_map[tc_id].append(step)

        execution_results: list[dict[str, Any]] = []
        for tc in test_data.get("TEST_CASES", []):
            tc_id = tc["TEST_CASE_ID"]
            tc_description = tc.get("DESCRIPTION", "")
            steps_for_tc = test_case_map.get(tc_id, [])
            total_tc_time = sum(s.get("duration", 0) for s in steps_for_tc)

            fail_steps = [s for s in steps_for_tc if s["result"].upper() == "FAIL"]
            if fail_steps:
                for fail_step in fail_steps:
                    execution_results.append(
                        {
                            "test_case": tc_id,
                            "description": tc_description,
                            "step": f"{fail_step['step_number']} : {fail_step['step_title']}",
                            "status": fail_step["result"],
                            "error_message": fail_step.get("text", "No Error Message"),
                            "step_id": fail_step["step_id"],
                            "time": total_tc_time,
                        }
                    )
            else:
                if steps_for_tc:
                    max_step_num = max(s["step_number"] for s in steps_for_tc)
                    step_label = f"1 - {max_step_num}"
                else:
                    step_label = "No Steps"

                execution_results.append(
                    {
                        "test_case": tc_id,
                        "description": tc_description,
                        "step": step_label,
                        "status": "PASS",
                        "error_message": "",
                        "step_id": None,
                        "time": total_tc_time,
                    }
                )

        return execution_results

    # ------------------------------------------------------------------ #
    #  Private helpers                                                     #
    # ------------------------------------------------------------------ #

    def _detect_root_cause(
        self, status_code: int | str | None, error_message: str | None
    ) -> str | None:
        """Heuristically classify the root cause of a failure.

        Args:
            status_code:   HTTP status code (int or string digit), or None.
            error_message: Error text from the failing step.

        Returns:
            str | None: Root cause label or None if undetermined.
        """
        code = int(status_code) if str(status_code or "").isdigit() else 0
        if code >= 500:
            return "SERVER ERR"
        if code in (401, 403):
            return "AUTH ERROR"
        msg = str(error_message or "").lower()
        if "timeout" in msg:
            return "TIMEOUT"
        if "mismatch" in msg or "expected" in msg:
            return "MISMATCH"
        return None

    def _handle_screenshot(
        self,
        screenshot: bool,
        test_dir: str | None,
        description: str = "",
        step_title: str | None = None,
        status: str | None = None,
    ) -> tuple[str | None, str]:
        """Capture or reuse a screenshot and return (path, html_snippet).

        - screenshot=True  → capture a new screenshot to Screenshots/step_N.png
        - screenshot=False → check if Screenshots/step_N.png already exists and reuse it

        After a NEW capture succeeds, applies annotations (TextOverlay + StepBadge)
        based on report.yaml ``screenshot.annotation`` config. Reused screenshots
        are NOT re-annotated to avoid stacking overlays.
        """
        if not test_dir:
            return None, ""

        screenshot_dir = os.path.join(test_dir, "Screenshots")
        os.makedirs(screenshot_dir, exist_ok=True)
        screenshot_path = os.path.join(screenshot_dir, f"step_{self.step_counter}.png")

        capture_succeeded = False

        if screenshot:
            try:
                captured_via_browser = False

                # Try Browser library (Playwright) first — captures the actual
                # browser viewport, independent of which monitor the browser
                # is displayed on (fixes multi-monitor screenshot bug).
                try:
                    from robot.libraries.BuiltIn import BuiltIn  # pyright: ignore[reportMissingImports]
                    builtin = BuiltIn()
                    browser_lib = builtin.get_library_instance("Browser")
                    if browser_lib is None:
                        logging.info(
                            "[Screenshot] Browser library not loaded — using desktop capture"
                        )
                    else:
                        result_path = browser_lib.take_screenshot(
                            filename=screenshot_path,
                            fullPage=False,
                            log_screenshot=False,
                        )
                        # Verify file actually exists at expected path
                        if os.path.exists(screenshot_path):
                            captured_via_browser = True
                            logging.info(f"[Screenshot] ✓ Captured via Browser library at: {screenshot_path}")
                        elif result_path and os.path.exists(str(result_path)):
                            # Browser library saved to different path — copy to expected location
                            import shutil
                            shutil.copy(str(result_path), screenshot_path)
                            captured_via_browser = True
                            logging.info(
                                f"[Screenshot] ✓ Copied from Browser library output: {result_path} → {screenshot_path}"
                            )
                        else:
                            logging.warning(
                                f"[Screenshot] Browser library returned but file not found — "
                                f"expected: {screenshot_path}, returned: {result_path}"
                            )
                except Exception as browser_err:
                    logging.warning(
                        f"[Screenshot] Browser library capture failed, falling back to desktop: {browser_err}"
                    )

                # Fallback: desktop capture for non-browser tests (API-only, mobile, etc.)
                if not captured_via_browser:
                    import sys
                    if sys.platform == "darwin":
                        import subprocess
                        subprocess.run(["screencapture", "-x", screenshot_path], check=True)
                    else:
                        from PIL import ImageGrab
                        ImageGrab.grab().save(screenshot_path)
                    logging.info(f"[Screenshot] Captured via desktop capture (fallback) at: {screenshot_path}")
                capture_succeeded = True
            except Exception as e:
                logging.error(EM.SCREENSHOT_CAPTURE_FAILED.format(error=e))
                return None, ""
        elif not os.path.exists(screenshot_path):
            logging.warning(f"No existing screenshot found at: {screenshot_path}")
            return None, ""
        else:
            logging.info(f"Using existing screenshot at: {screenshot_path}")

        # Apply text-overlay annotations only on fresh captures (not reused files).
        # Step badges are deferred — they need /total which isn't known until the
        # test case ends. See _finalize_test_case_badges().
        if capture_succeeded:
            self._apply_annotations(screenshot_path, step_title=step_title, status=status, test_dir=test_dir)
            tc_id = self.current_test_case_id or "_unknown"
            self._step_paths_by_tc.setdefault(tc_id, []).append({
                "path": screenshot_path,
                "n": self.step_counter,
                "status": (status or "INFO").upper(),
                "test_dir": test_dir,
            })

        relative_path = os.path.relpath(screenshot_path, os.path.dirname(self.report_file_path))
        logging.info(f"Relative path for HTML: {relative_path}")
        screenshot_html = f"""
                <p class="mt-3 font-semibold">Screenshot:</p>
                <img src="{relative_path}"
                    alt="Step Screenshot"
                    style="max-width:100%;max-height:280px;object-fit:contain;border:1px solid var(--border);border-radius:var(--radius);cursor:zoom-in;display:block;margin-top:0.5rem;transition:opacity .15s" onclick="openImageModal(this.src)" title="คลิกเพื่อขยาย"/>
                """
        return screenshot_path, screenshot_html

    # ─── Screenshot annotation helpers ──────────────────────────────────────
    # Applies TextOverlay + StepBadge to captured screenshots based on
    # report.yaml ``screenshot.annotation`` config. See
    # ``modules/screenshot_enhancer/annotator.py`` for renderer details.

    def _apply_annotations(
        self,
        screenshot_path: str,
        step_title: str | None = None,
        status: str | None = None,
        test_dir: str | None = None,
    ) -> None:
        """Apply text overlay + step badge annotations to a screenshot.

        Loads config from report.yaml on first call (cached). Failures are
        logged but never abort the step — original screenshot is preserved.
        """
        try:
            config = self._get_screenshot_annotation_config(test_dir)
            if not config.get("enabled", True):
                return

            annotations = self._build_annotations(config, step_title, status)
            if not annotations:
                return

            from .screenshot_enhancer import ScreenshotAnnotator

            annotator = ScreenshotAnnotator()
            annotator.annotate(screenshot_path, annotations)
            logging.info(
                f"[Screenshot] Applied {len(annotations)} annotation(s) to {screenshot_path}"
            )
        except Exception as e:
            logging.warning(f"[Screenshot] Annotation failed (non-fatal): {e}")

    def _build_annotations(
        self,
        config: dict,
        step_title: str | None,
        status: str | None,
    ) -> list:
        """Build a list of TextOverlay annotations to apply during capture.

        StepBadge is intentionally NOT built here — it requires the per-test-case
        total step count which is unknown until the test case ends. Badges are
        applied later in ``finalize_step_badges()`` (called when a test case
        transitions or at suite end).
        """
        from .screenshot_enhancer import TextOverlay

        annotations: list = []

        text_cfg = config.get("text_overlay", {}) or {}
        if text_cfg.get("enabled", True):
            timestamp_format = text_cfg.get("timestamp_format", "%Y-%m-%d %H:%M")
            main_text = self._format_overlay_content(
                text_cfg.get("content", "{step_title}"),
                step_title, status, timestamp_format,
            )
            subtitle_text = self._format_overlay_content(
                text_cfg.get("subtitle", ""),
                step_title, status, timestamp_format,
            ) if text_cfg.get("subtitle") else ""

            if main_text:
                annotations.append(
                    TextOverlay(
                        text=main_text,
                        subtitle=subtitle_text,
                        position=text_cfg.get("position", "bottom"),
                        bg_color=tuple(text_cfg.get("bg_color", [24, 24, 27])),
                        text_color=tuple(text_cfg.get("text_color", [250, 250, 250])),
                        subtitle_color=tuple(text_cfg.get("subtitle_color", [161, 161, 170])),
                        font_size=int(text_cfg.get("font_size", 18)),
                        subtitle_font_size=int(text_cfg.get("subtitle_font_size", 13)),
                        max_width_ratio=float(text_cfg.get("max_width_ratio", 0.96)),
                    )
                )

        return annotations

    def _format_overlay_content(
        self,
        template: str,
        step_title: str | None,
        status: str | None,
        timestamp_format: str = "%Y-%m-%d %H:%M",
    ) -> str:
        """Substitute placeholders in the text overlay format string.

        Supported placeholders:
            {step_title}  — step title from APPEND
            {step_number} — 1-indexed counter
            {status}      — PASS / FAIL / INFO / WARNING
            {timestamp}   — current time (formatted by ``timestamp_format``)
            {test_id}     — current test case ID
            {phase}       — current phase (STEP / RESULT)
        """
        import datetime

        placeholders = {
            "step_title":  step_title or "",
            "step_number": str(self.step_counter),
            "status":      (status or "INFO").upper(),
            "timestamp":   datetime.datetime.now().strftime(timestamp_format),
            "test_id":     self.current_test_case_id or "",
            "phase":       (self._current_phase or "").upper(),
        }
        try:
            return template.format(**placeholders).strip()
        except Exception as e:
            logging.warning(
                f"[Screenshot] Overlay format failed ({template!r}): {e} — using step_title"
            )
            return step_title or ""


    def _get_screenshot_annotation_config(self, test_dir: str | None) -> dict:
        """Lazy-load and cache the ``screenshot.annotation`` config block.

        Falls back to ``DEFAULT_CONFIG`` from ..report_config_loader if
        report.yaml cannot be located or fails to parse.
        """
        cached = getattr(self, "_cached_annotation_config", None)
        if cached is not None:
            return cached

        config: dict = {}
        try:
            from ..report_config_loader import (
                DEFAULT_CONFIG,
                load_report_config,
            )
            search_path = test_dir or os.getcwd()
            loaded = load_report_config(search_path) or {}
            config = (
                loaded.get("screenshot", {}).get("annotation")
                or DEFAULT_CONFIG.get("screenshot", {}).get("annotation", {})
            )
        except Exception as e:
            logging.warning(
                f"[Screenshot] Failed to load annotation config — using built-in defaults: {e}"
            )
            config = {
                "enabled": True,
                "text_overlay": {"enabled": True, "position": "bottom", "content": "{step_title}"},
                "step_badge":   {"enabled": True, "position": "top-left", "size": 56},
            }

        self._cached_annotation_config = config
        return config

    # ─── Deferred step badge finalization ──────────────────────────────────
    # Step badges with "N/total" can only be rendered when total is known —
    # i.e., when the test case ends. We defer the badge render and apply it
    # to all captured screenshots once the count is final.

    def finalize_all(self) -> None:
        """Finalize step badges for ALL test cases that haven't been finalized.

        Called by ``XLibraryResult.generate_html`` at suite end to ensure the
        currently-active test case (which never sees a ``set_current_test_case_id``
        transition) gets its badges rendered.
        """
        for tc_id in list(self._step_paths_by_tc.keys()):
            self._finalize_test_case_badges(tc_id)

    def _finalize_test_case_badges(self, tc_id: str) -> None:
        """Render step badges with ``N/total`` onto every screenshot of *tc_id*.

        After rendering, the test case's tracked path list is cleared so that
        a subsequent ``finalize_all`` call is a no-op for this TC.
        """
        steps = self._step_paths_by_tc.get(tc_id, [])
        if not steps:
            return

        total_screenshots = len(steps)
        # Badge denominator uses the TC's max step_number across ALL steps
        # (including non-screenshot ones like API responses) so "N/total"
        # matches the step counter shown in the HTML report sidebar.
        badge_total = max(
            (s.get("step_number", 0) for s in self.steps if s.get("test_case_id") == tc_id),
            default=total_screenshots,
        )
        try:
            from .screenshot_enhancer import ScreenshotAnnotator, StepBadge

            # Pull badge config once (use first step's test_dir as search anchor)
            anchor_test_dir = steps[0].get("test_dir")
            cfg = self._get_screenshot_annotation_config(anchor_test_dir)
            badge_cfg = (cfg.get("step_badge") or {})
            if not badge_cfg.get("enabled", True):
                # Badge disabled — clear tracking and bail
                self._step_paths_by_tc.pop(tc_id, None)
                return

            annotator = ScreenshotAnnotator()
            applied = 0
            for step_info in steps:
                path = step_info.get("path")
                if not path or not os.path.exists(path):
                    continue
                badge = StepBadge(
                    step_number=int(step_info.get("n", 0)),
                    total=badge_total,
                    status=step_info.get("status", "INFO"),
                    position=badge_cfg.get("position", "top-left"),
                    size=int(badge_cfg.get("size", 56)),
                    show_status_icon=bool(badge_cfg.get("show_status_icon", True)),
                )
                annotator.annotate(path, [badge])
                applied += 1

            logging.info(
                f"[Screenshot] Finalized {applied}/{total_screenshots} step badges "
                f"for test case '{tc_id}' (badge denominator: {badge_total})"
            )
        except Exception as e:
            logging.warning(
                f"[Screenshot] Failed to finalize step badges for '{tc_id}': {e}"
            )
        finally:
            # Always clear so we don't re-finalize even on partial failure
            self._step_paths_by_tc.pop(tc_id, None)

    def _handle_attachment(self, attachment_path: str | None) -> str:
        """Return an HTML download link for *attachment_path*, or empty string."""
        if attachment_path and os.path.isfile(attachment_path):
            attachment_name = os.path.basename(attachment_path)
            attachment_ext = os.path.splitext(attachment_name)[1].lower()
            file_size = os.path.getsize(attachment_path)
            readable_size = self._get_readable_file_size(file_size)

            # Emoji icon map for common file types
            _ICON_MAP = {
                ".pdf": "📄", ".doc": "📝", ".docx": "📝",
                ".xls": "📊", ".xlsx": "📊",
                ".png": "🖼️", ".jpg": "🖼️", ".jpeg": "🖼️",
                ".zip": "📦", ".txt": "📋",
            }
            icon_svg = _ICON_MAP.get(attachment_ext, "📎")

            relative_path = os.path.relpath(
                attachment_path, os.path.dirname(self.report_file_path)
            )
            logging.info(f"Attachment saved at: {attachment_path}")
            logging.info(f"Relative path for HTML: {relative_path}")

            return f"""
            <div class="mt-4">
                <strong class="block mb-1">Attachment:</strong>
                <a href="{relative_path}" download="{attachment_name}"
                class="inline-flex items-center px-4 py-2 border border-blue-500 text-blue-600 rounded-md
                        hover:bg-blue-50 transition transform active:bg-blue-800 active:text-white active:scale-95">
                    {icon_svg}
                    <span class="ml-2">{attachment_name}</span>
                    <span class="ml-auto text-gray-500 text-xs">({readable_size})</span>
                </a>
            </div>
            """
        return ""

    def _get_readable_file_size(self, size: float, decimal_places: int = 2) -> str:
        """Return a human-readable file size string."""
        for unit in ["B", "KB", "MB", "GB", "TB"]:
            if size < 1024.0:
                return f"{size:.{decimal_places}f} {unit}"
            size /= 1024.0
        return f"{size:.{decimal_places}f} PB"

    def _create_result_data(
        self,
        test_case: dict[str, Any],
        status: str,
        error_message: str,
        duration: float = 0.0,
    ) -> dict[str, Any]:
        return {
            "test_case": test_case.get("TEST_CASE_ID", "N/A"),
            "description": test_case.get("DESCRIPTION", "N/A"),
            "status": status,
            "error_message": error_message or "No Error Message",
            "duration": duration,
        }

    def _calculate_test_case_duration(self, test_case_id: str) -> float:
        """Sum the duration of all steps belonging to *test_case_id*."""
        total_duration: float = 0.0
        for step in self.steps:
            if step.get("test_case_id") == test_case_id:
                total_duration += step.get("duration", 0.0)
        return round(total_duration, 2)
