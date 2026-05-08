# -*- coding: utf-8 -*-
"""
modules/html_generator.py
-------------------------
HtmlGenerator — creates and updates self-contained HTML report files
using Jinja2 templates (refactored from inline string construction).

Public keywords (Robot Framework):
    Setup Generate HTML Report
    Write Steps To HTML
"""

from __future__ import annotations

import copy
import json
import logging
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from robot.api.deco import keyword  # pyright: ignore[reportMissingImports]

from ..errors import ErrorMessages as EM, ReportGenerationError, FileOperationError
from ..template_engine import TemplateEngine

__all__ = ["HtmlGenerator"]


class HtmlGenerator:
    """
    Generates and updates HTML report files.

    Requires a *step_provider* that exposes:
        - ``.steps``                — list of step dicts
        - ``.current_test_case_id`` — str | None
        - ``.start_time``           — float (epoch seconds)
        - ``.report_file_path``     — str (set by generate_html)

    In the monolithic ``XLibraryResult`` class these attributes live on the
    same object; when used standalone, pass a ``StepLogger`` instance.
    """

    def __init__(self, step_provider: Any = None, custom_template_dir: str | None = None) -> None:
        self._sp = step_provider  # StepLogger (or XLibraryResult) instance
        self._engine = TemplateEngine(custom_template_dir)

    # ------------------------------------------------------------------ #
    #  Convenience properties that delegate to step_provider               #
    # ------------------------------------------------------------------ #

    @property
    def _steps(self) -> list[dict[str, Any]]:
        return self._sp.steps if self._sp else []

    @property
    def _start_time(self) -> float:
        return self._sp.start_time if self._sp else time.time()

    @property
    def _report_file_path(self) -> str:
        return self._sp.report_file_path if self._sp else ""

    # ------------------------------------------------------------------ #
    #  Public Robot Framework keywords                                     #
    # ------------------------------------------------------------------ #

    @keyword("Setup Generate HTML Report")
    def generate_html(
        self,
        custom_library: Any,
        file_path: str,
        title: str,
        api_config: dict[str, Any],
        original_test_data: dict[str, Any],
        profile_data: Any,
        test_type: str = "api",
        environment: str | None = None,
        logo_src: str | None = None,
        report_config: dict[str, Any] | None = None,
    ) -> None:
        """
        Generate the initial HTML report template and write it to *file_path*.

        Args:
            custom_library:      Instance of ApiTestDriven.
            file_path:           Absolute path for the HTML output file.
            title:               Report title shown in browser tab and header.
            api_config:          API configuration dict (may be empty for UI tests).
            original_test_data:  Test data dict (may be empty for UI tests).
            profile_data:        Profile / user label shown in the header.
            test_type:           'api' | 'ui' | 'data' | 'mixed'  (default 'api').
            logo_src:            Logo URL or data URI for the report header (optional).
            report_config:       Report configuration from report.yaml (optional).
        """
        self._report_config = report_config
        try:
            formatted_original_test_data = json.dumps(
                original_test_data, indent=4, ensure_ascii=False
            )
            formatted_api_config = json.dumps(api_config, indent=4, ensure_ascii=False)

            html_template = self._create_html_template(
                title=title,
                profile_data=profile_data,
                api_config=formatted_api_config,
                original_test_data=formatted_original_test_data,
                test_type=test_type,
                environment=environment,
                logo_src=logo_src,
            )

            os.makedirs(os.path.dirname(file_path), exist_ok=True)

            # Propagate path back to step_provider so screenshots resolve correctly
            if self._sp is not None:
                self._sp.report_file_path = file_path
                self._sp.test_type = test_type

            with open(file_path, "w", encoding="utf-8") as fh:
                fh.write(html_template)

            logging.info(
                f"HTML Report template generated at {file_path} (test_type={test_type})"
            )

        except Exception as e:
            logging.error(EM.REPORT_GENERATE_FAILED.format(error=e))
            raise


    @keyword("Write Steps To HTML")
    def write_steps_to_html(
        self,
        file_path: str,
        status: str,
        execution_results: list[dict[str, Any]],
        api_config: dict[str, Any] | None,
        test_data: dict[str, Any] | None,
        profile_data: Any,
        max_retries: int = 3,
    ) -> None:
        """
        Finalise the HTML report by injecting steps, metrics, and results table.

        Also generates one per-TC HTML file for each test_case_id found in
        *execution_results* via _write_single_test_case_html.
        """
        metrics = self._compute_metrics(execution_results)
        steps_by_tc = self._group_steps_by_tc(self._steps)

        try:
            with open(file_path, "r", encoding="utf-8") as fh:
                existing_content = fh.read()
        except OSError as e:
            # Read failure is fatal — cannot proceed without base template
            # contents. Raise so caller (Suite Teardown) sees the failure
            # instead of silently losing all step logs accumulated so far.
            logging.error(EM.REPORT_READ_FAILED.format(path=file_path))
            raise FileOperationError(
                EM.REPORT_READ_FAILED.format(path=file_path),
                details={"file_path": file_path, "cause": str(e)},
            ) from e

        updated_content = self._update_html_content(
            existing_content,
            metrics=metrics,
            execution_results=execution_results,
            steps_by_tc=steps_by_tc,
        )

        # Atomic write: write to .tmp then os.replace() — prevents partial
        # writes from leaving the report half-corrupted if the process is
        # killed mid-write. Retries on transient errors (disk full, locked).
        last_error: Exception | None = None
        for attempt in range(1, max_retries + 1):
            tmp_path = f"{file_path}.tmp.{os.getpid()}"
            try:
                with open(tmp_path, "w", encoding="utf-8") as fh:
                    fh.write(updated_content)
                    fh.flush()
                    try:
                        os.fsync(fh.fileno())  # durability — not all OSes support
                    except (OSError, AttributeError):
                        pass
                # Atomic on POSIX, near-atomic on Windows ≥ Vista
                os.replace(tmp_path, file_path)
                last_error = None
                break
            except OSError as e:
                last_error = e
                logging.error(
                    EM.REPORT_WRITE_FAILED.format(attempts=attempt, path=file_path)
                    + f" — {type(e).__name__}: {e}"
                )
                # Cleanup tmp file before retrying
                try:
                    if os.path.exists(tmp_path):
                        os.remove(tmp_path)
                except OSError:
                    pass
                # Exponential backoff between attempts (skip on last attempt)
                if attempt < max_retries:
                    time.sleep(0.1 * (2 ** (attempt - 1)))

        if last_error is not None:
            # All retries exhausted — caller MUST know to surface this in
            # Robot Framework as a Suite Teardown failure.
            raise ReportGenerationError(
                EM.REPORT_WRITE_FAILED.format(
                    attempts=max_retries, path=file_path
                ),
                details={"file_path": file_path, "cause": str(last_error)},
            ) from last_error

        test_case_ids = list({r["test_case"] for r in execution_results})
        for tc_id in test_case_ids:
            single_tc_file = self._build_file_name_for_single_case(file_path, tc_id)
            self._write_single_test_case_html(
                file_path=single_tc_file,
                test_case_id=tc_id,
                execution_results=execution_results,
                api_config=api_config,
                test_data=test_data,
                profile_data=profile_data,
                max_retries=max_retries,
            )

    # ------------------------------------------------------------------ #
    #  Internal — HTML template construction via Jinja2                    #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _get_rf_version() -> str:
        """Return the installed Robot Framework version string."""
        try:
            from robot.version import VERSION  # pyright: ignore[reportMissingImports]
            return VERSION
        except Exception:
            return "N/A"

    def _load_asset_safe(self, filename: str, fallback: str = "") -> str:
        """Load a template asset; return *fallback* if the file is not found."""
        try:
            return self._engine.load_asset(filename)
        except Exception:
            return fallback

    def _create_html_template(
        self,
        title: str,
        profile_data: Any,
        api_config: str,
        original_test_data: str,
        test_type: str = "api",
        environment: str | None = None,
        logo_src: str | None = None,
    ) -> str:
        """Render the full initial HTML report page using base.html template."""
        report_config = getattr(self, "_report_config", None)
        if report_config is None:
            import copy
            from ..report_config_loader import DEFAULT_CONFIG
            report_config = copy.deepcopy(DEFAULT_CONFIG)
            report_config.setdefault("project", {})["logo_src"] = logo_src or ""
        ts_fmt = report_config.get("report", {}).get("date_format", "%Y-%m-%d %H:%M:%S")
        current_date = datetime.now().strftime(ts_fmt)

        # v2 design system assets (preferred)
        design_system_css = self._load_asset_safe("design-system.css")
        components_css = self._load_asset_safe("components.css")
        json_viewer_css = self._load_asset_safe("json-viewer-v2.css") or self._load_asset_safe("json-viewer.css")
        json_viewer_js = self._load_asset_safe("json-viewer-v2.js") or self._load_asset_safe("json-viewer.js")
        js = self._load_asset_safe("app.js") or self._load_asset_safe("main.js")
        # Keep legacy css/main.css in context for old templates that still reference it
        css = self._load_asset_safe("main.css")
        # Print stylesheet — auto-applied via @media print, enables Cmd-P → Save as PDF
        print_css = self._load_asset_safe("print.css")

        return self._engine.render(
            "base.html",
            title=title,
            # v2 assets — names must match head.html template variables
            design_system_css=design_system_css,
            components_css=components_css,
            json_viewer_v2_css=json_viewer_css,
            json_viewer_v2_js=json_viewer_js,
            app_js=js,
            print_css=print_css,
            # legacy asset (backward compat)
            css=css,
            # data
            profile_data=profile_data,
            api_config=api_config,
            original_test_data=original_test_data,
            test_type=test_type,
            current_date=current_date,
            environment=environment,
            rf_version=self._get_rf_version(),
            logo_src=logo_src,
            report_config=report_config,
        )

    # ------------------------------------------------------------------ #
    #  Internal — content update helpers                                  #
    # ------------------------------------------------------------------ #

    def _update_html_content(self, existing_content: str, **kwargs: Any) -> str:
        """
        Inject metrics, results table, and step logs into the existing HTML.

        Replaces the step-logs div placeholder with the full content block
        rendered from the injected_content.html template.
        """
        metrics = kwargs.get("metrics", {})
        execution_results = kwargs.get("execution_results", [])
        steps_by_tc = kwargs.get("steps_by_tc", {})

        content_html = self._engine.render(
            "partials/injected_content.html",
            metrics=metrics,
            execution_results=execution_results,
            steps_by_tc=steps_by_tc,
        )

        if '<div id="step-logs">' in existing_content:
            updated_content = existing_content.replace(
                '<div id="step-logs">',
                f'<div id="step-logs" class="mt-8">{content_html}',
            )
        else:
            updated_content = (
                existing_content
                + f'\n            <div id="step-logs" class="mt-8">\n'
                + f"                {content_html}\n"
                + "            </div>\n"
            )
        return updated_content

    # ------------------------------------------------------------------ #
    #  Internal — computation helpers (no HTML, pure data)                 #
    # ------------------------------------------------------------------ #

    def _compute_metrics(self, execution_results: list[dict[str, Any]]) -> dict[str, Any]:
        """Compute metrics dict from execution_results for template rendering."""
        total_test_cases = len(set(result["test_case"] for result in execution_results))
        failed_test_cases = len(
            set(
                result["test_case"]
                for result in execution_results
                if result["status"].upper() == "FAIL"
            )
        )
        passed_test_cases = total_test_cases - failed_test_cases
        pass_rate = (
            (passed_test_cases / total_test_cases) * 100 if total_test_cases > 0 else 0
        )
        total_time = time.time() - self._start_time

        return {
            "total": total_test_cases,
            "passed": passed_test_cases,
            "failed": failed_test_cases,
            "pass_rate": pass_rate,
            "pass_rate_str": f"{pass_rate:.1f}",
            "duration": f"{total_time:.2f}",
        }

    @staticmethod
    def _group_steps_by_tc(steps: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
        """Group steps by test_case_id and compute relative dur_bar_width per step.

        ``dur_bar_width`` is an integer (0–60) representing the step duration as a
        fraction of the slowest step in the same test case, scaled to a 60 px bar.
        """
        steps_by_tc: dict[str, list[dict[str, Any]]] = {}
        for step in steps:
            tc_id = step.get("test_case_id", "Unknown")
            if tc_id not in steps_by_tc:
                steps_by_tc[tc_id] = []
            steps_by_tc[tc_id].append(step)

        for tc_steps in steps_by_tc.values():
            max_dur = max((s.get("duration", 0) or 0 for s in tc_steps), default=0)
            # Find last FAIL step to mark as critical (fail-hl highlight)
            last_fail_idx = None
            for i, step in enumerate(tc_steps):
                if step.get("result", "").upper() == "FAIL":
                    last_fail_idx = i
            for i, step in enumerate(tc_steps):
                dur = step.get("duration", 0) or 0
                step["dur_bar_width"] = int((dur / max_dur) * 60) if max_dur > 0 else 0
                step["is_critical"] = (i == last_fail_idx)

        return steps_by_tc

    def _build_file_name_for_single_case(self, combined_file_path: str, test_case_id: str) -> str:
        """Return the per-TC HTML file path derived from the combined report path."""
        original = Path(combined_file_path)
        parent = original.parent
        new_file_name = f"{original.stem}_{test_case_id}{original.suffix}"
        return str(parent / new_file_name)

    def _write_single_test_case_html(
        self,
        file_path: str,
        test_case_id: str,
        execution_results: list[dict[str, Any]],
        api_config: dict[str, Any] | None,
        test_data: dict[str, Any] | None,
        profile_data: Any,
        max_retries: int = 3,
    ) -> None:
        """
        Write a standalone HTML file for a single test case.

        Filters self._steps and execution_results to the given test_case_id,
        then builds a complete self-contained HTML document.
        """
        step_only = [s for s in self._steps if s.get("test_case_id") == test_case_id]

        single_execution_results = [
            res for res in execution_results if res["test_case"] == test_case_id
        ]

        metrics = self._compute_metrics(single_execution_results)
        steps_by_tc = self._group_steps_by_tc(step_only)

        single_test_data: dict[str, Any] = {"TEST_CASES": []}
        # Guard against None — keyword signature allows test_data=None and
        # docstring advertises it. Without this guard we'd crash with
        # "argument of type 'NoneType' is not iterable" inside Suite Teardown.
        if test_data and "TEST_CASES" in test_data:
            for tc in test_data["TEST_CASES"]:
                if tc.get("TEST_CASE_ID") == test_case_id:
                    single_test_data["TEST_CASES"].append(tc)
                    break

        formatted_api_config = json.dumps(api_config, indent=4, ensure_ascii=False)
        formatted_original_test_data = json.dumps(
            single_test_data, indent=4, ensure_ascii=False
        )

        base_html = self._create_html_template(
            title=f"Report for {test_case_id}",
            profile_data=profile_data,
            api_config=formatted_api_config,
            original_test_data=formatted_original_test_data,
        )
        updated_content = self._update_html_content(
            existing_content=base_html,
            metrics=metrics,
            execution_results=single_execution_results,
            steps_by_tc=steps_by_tc,
        )

        # Atomic write: same pattern as write_steps_to_html. Without this,
        # a crash mid-write left a half-corrupted per-TC report on disk and
        # the caller had no idea (the loop just `break`-ed without raising).
        last_error: Exception | None = None
        for attempt in range(1, max_retries + 1):
            tmp_path = f"{file_path}.tmp.{os.getpid()}"
            try:
                with open(tmp_path, "w", encoding="utf-8") as fh:
                    fh.write(updated_content)
                    fh.flush()
                    try:
                        os.fsync(fh.fileno())
                    except (OSError, AttributeError):
                        pass
                os.replace(tmp_path, file_path)
                last_error = None
                break
            except OSError as e:
                last_error = e
                logging.error(
                    EM.REPORT_WRITE_FAILED.format(attempts=attempt, path=file_path)
                    + f" — {type(e).__name__}: {e}"
                )
                try:
                    if os.path.exists(tmp_path):
                        os.remove(tmp_path)
                except OSError:
                    pass
                if attempt < max_retries:
                    time.sleep(0.1 * (2 ** (attempt - 1)))

        if last_error is not None:
            raise ReportGenerationError(
                EM.REPORT_WRITE_FAILED.format(
                    attempts=max_retries, path=file_path
                ),
                details={"file_path": file_path, "cause": str(last_error)},
            ) from last_error
