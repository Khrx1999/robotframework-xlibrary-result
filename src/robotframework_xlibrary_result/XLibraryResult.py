# -*- coding: utf-8 -*-
from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import Any

from robot.api.deco import keyword  # pyright: ignore[reportMissingImports]

from .modules.step_logger import StepLogger
from .modules.html_generator import HtmlGenerator
from .modules.api_logger import ApiLogger
from .modules.data_comparator import DataComparator
from .modules.image_processor import ImageProcessor, ImageDecodeError
from .modules.schema_validator import SchemaValidator

logging.basicConfig(
    level=logging.ERROR,
    format='%(asctime)s %(levelname)s:%(message)s'
)


class XLibraryResult:
    """
    คลาสหลักสำหรับสร้าง HTML Report ใน Robot Framework
    ทำหน้าที่เป็น Facade — รับ keyword แล้ว delegate ไปยัง module เฉพาะทาง
    รองรับ backward compatible กับ keyword API ทุกเวอร์ชัน
    """
    ROBOT_LIBRARY_SCOPE = 'GLOBAL'

    def __init__(self, custom_template_dir: str | None = None) -> None:
        self.logger: logging.Logger = logging.getLogger(self.__class__.__name__)
        self.start_time: float = time.time()
        self.last_step_end_time: float = self.start_time
        self.additional_context: dict[str, Any] = {}

        # Core state holder — single source of truth for step logging
        self._step_logger: StepLogger = StepLogger()
        self._step_logger.start_time = self.start_time

        # Modules receive the StepLogger's bound method directly (no wrapping closure).
        # This eliminates the indirection of an intermediate callback.
        log_step = self._step_logger.append_step_to_list

        self._html_generator: HtmlGenerator = HtmlGenerator(step_provider=self._step_logger, custom_template_dir=custom_template_dir)
        self._api_logger: ApiLogger = ApiLogger(step_log_callback=log_step)
        self._data_comparator: DataComparator = DataComparator(step_log_callback=log_step)
        self._image_processor: ImageProcessor = ImageProcessor(
            step_log_callback=log_step,
            get_base_directory_callback=self._get_base_directory
        )
        self._schema_validator: SchemaValidator = SchemaValidator(step_log_callback=log_step)

    @property
    def steps(self) -> list[dict[str, Any]]:
        return self._step_logger.steps

    @steps.setter
    def steps(self, value: list[dict[str, Any]]) -> None:
        self._step_logger.steps = value

    @property
    def current_test_case_id(self) -> str | None:
        return self._step_logger.current_test_case_id

    @current_test_case_id.setter
    def current_test_case_id(self, value: str | None) -> None:
        self._step_logger.current_test_case_id = value

    @property
    def step_counter(self) -> int:
        return self._step_logger.step_counter

    @step_counter.setter
    def step_counter(self, value: int) -> None:
        self._step_logger.step_counter = value

    @property
    def report_file_path(self) -> str:
        return self._step_logger.report_file_path

    @report_file_path.setter
    def report_file_path(self, value: str) -> None:
        self._step_logger.report_file_path = value

    @property
    def last_fail_step_id(self) -> str | None:
        return self._step_logger.last_fail_step_id

    @last_fail_step_id.setter
    def last_fail_step_id(self, value: str | None) -> None:
        self._step_logger.last_fail_step_id = value

    def _get_base_directory(self) -> str:
        """Get output directory for image comparison files.

        Returns os.path.dirname(report_file_path) when a report file is
        already configured — this ensures the images/ folder ends up
        beside the HTML report, so relative src="images/..." resolves
        correctly in the browser (same pattern as screenshots in step_logger).
        Falls back to ${OUTPUT DIR} / cwd for edge cases.
        """
        if self.report_file_path:
            return os.path.dirname(self.report_file_path)
        try:
            from robot.libraries.BuiltIn import BuiltIn  # pyright: ignore[reportMissingImports]
            output_dir = BuiltIn().get_variable_value("${OUTPUT DIR}")
            return output_dir if output_dir else "."
        except Exception:
            return "."

    @keyword("Load Report Config")
    def load_report_config(self, search_path: str | None = None) -> dict[str, Any]:
        """
        ***| Description |***
        - โหลด report config จาก YAML — รองรับ 3 modes (resolve ตามลำดับ):
          1. **Explicit YAML path** — ถ้า ``search_path`` เป็นไฟล์ ``.yaml`` /
             ``.yml`` ที่มีจริง → load ไฟล์นั้นตรง ๆ
          2. **Walk-up** — ถ้า ``search_path`` เป็น test file หรือโฟลเดอร์
             → walk ขึ้นไปหา ``CONFIG/REPORT_CONFIG/report.yaml`` (ลึก 10 ระดับ)
          3. **Bundled fallback** — ไม่พบทั้งสองอย่าง → ใช้
             ``defaults/report.yaml`` ที่ฝังมากับ package
        - Missing keys ถูกเติมจาก ``DEFAULT_CONFIG`` อัตโนมัติ → caller ไม่ต้องเช็ค None
        - ถ้าไม่ระบุ ``search_path`` → ใช้ ``${SUITE SOURCE}`` ของ Robot (หรือ ``cwd``
          เมื่อรันนอก Robot context)

        ***| Example |***
        | # Mode 2 — walk up จาก test file หา CONFIG/REPORT_CONFIG/report.yaml |
        | *`${REPORT_CONFIG}=`* | *`Load Report Config`* | *`${SUITE SOURCE}`* |
        | # Mode 3 — bundled defaults (ไม่ส่ง argument) |
        | *`${REPORT_CONFIG}=`* | *`Load Report Config`* |
        | # Mode 1 — explicit YAML path (จะอยู่ที่ใดก็ได้) |
        | *`${REPORT_CONFIG}=`* | *`Load Report Config`* | *`${EXECDIR}/config/report.yaml`* |
        | # \\\\ ใช้ค่าจาก config |
        | *`${OUTPUT_NAME}=`*   | *`Set Variable`* | *`${REPORT_CONFIG}[report][filename]`* |
        | *`${LOGO_SRC}=`*      | *`Set Variable`* | *`${REPORT_CONFIG}[project][logo_src]`* |

        ***| Parameters |***
        - **`search_path`** *(optional)*:
          - path ของไฟล์ ``.yaml``/``.yml`` ที่มีจริง → load ตรง ๆ (Mode 1)
          - path ของ test file หรือโฟลเดอร์ → walk-up (Mode 2)
          - ไม่ส่ง → ใช้ ``${SUITE SOURCE}`` ของ Robot → ถ้าไม่ใช่ Robot ใช้ ``cwd``
            → fallback ลง bundled defaults
        """
        from .report_config_loader import load_report_config as _load

        if not search_path:
            try:
                from robot.libraries.BuiltIn import BuiltIn  # pyright: ignore[reportMissingImports]
                search_path = BuiltIn().get_variable_value("${SUITE SOURCE}")
            except Exception:
                search_path = None
        if not search_path:
            search_path = os.getcwd()

        return _load(search_path)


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
        ***| Description |***
        - [Step 1/3] เรียกใน ``Suite Setup`` ก่อน keyword อื่นทุกตัว — สร้างโครงสร้าง HTML report
        - Lifecycle: ``Setup Generate HTML Report`` → ``SET CURRENT TEST CASE ID`` → ``APPEND STEP TO HTML RESULT`` → ``ANALYZE REPORT ON TEST RESULT`` → ``Write Steps To HTML``

        ***| Parameters |***
        - **`custom_library`**: Robot Framework library instance
        - **`file_path`**: path ของ HTML file ที่จะสร้าง
        - **`title`**: หัวข้อที่แสดงบน HTML report
        - **`api_config`**: dict ของ api_endpoints ที่โหลดแล้ว
        - **`original_test_data`**: dict ของ test_data ที่โหลดแล้ว
        - **`profile_data`**: ข้อมูล profile ของ environment (DEV/SIT/UAT)
        - **`test_type`** *(optional)*: ``'api'`` (default) หรือ ``'ui'``
        - **`environment`** *(optional)*: ชื่อ environment ที่แสดงใน report header
        - **`logo_src`** *(optional)*: URL หรือ data URI ของ logo
        - **`report_config`** *(optional)*: Report config dict จาก report.yaml
        """
        return self._html_generator.generate_html(custom_library, file_path, title, api_config, original_test_data, profile_data, test_type, environment, logo_src, report_config)

    @keyword("Write Steps To HTML")
    def write_steps_to_html(
        self,
        file_path: str,
        status: str,
        execution_results: list[dict[str, Any]],
        api_config: dict[str, Any] | None = None,
        test_data: dict[str, Any] | None = None,
        profile_data: Any = None,
        max_retries: int = 3,
    ) -> None:
        """
        ***| Description |***
        - [Step 3/3] เรียกใน ``Suite Teardown`` เป็นตัวสุดท้าย — เขียน step logs ทั้งหมดลง HTML file
        - ⚠️ ถ้าไม่เรียก: HTML report จะ incomplete (ไม่มี step data)
        - Lifecycle: ``Setup Generate HTML Report`` → ... → ``Write Steps To HTML`` ← ตัวนี้

        ***| Example |***
        | *`Write Steps To HTML`* | *`${REPORT_PATH}`* | *`${SUITE_STATUS}`* | *`${EXEC_RESULTS}`* |
        | *`Write Steps To HTML`* | *`${REPORT_PATH}`* | *`PASS`* | *`${EXEC_RESULTS}`* | *`api_config=${API_CONFIG}`* | *`test_data=${TEST_DATA}`* |

        ***| Parameters |***
        - **`file_path`**: path ของ HTML file (ต้องตรงกับที่ใช้ใน ``Setup Generate HTML Report``)
        - **`status`**: ผลรวม suite: ``'PASS'`` หรือ ``'FAIL'``
        - **`execution_results`**: list ของ execution result dicts จาก ``ANALYZE REPORT`` หรือ ``Generate Execution Results From Steps``
        - **`api_config`** *(optional)*: dict ของ api_endpoints.json → ถ้าไม่ส่ง: ไม่มี endpoint details section
        - **`test_data`** *(optional)*: dict ของ test_data.json → ถ้าไม่ส่ง: ไม่มี test data summary
        - **`max_retries`** *(optional)*: จำนวนครั้ง retry ถ้า write ล้มเหลว (default: ``3``)
        """
        # Finalize step badges (N/total) for any test cases not yet finalized.
        # set_current_test_case_id transitions handle most cases, but the
        # final/only test case in a suite never sees a transition — this catches it.
        self._step_logger.finalize_all()
        return self._html_generator.write_steps_to_html(file_path, status, execution_results, api_config, test_data, profile_data, max_retries)

    @keyword("APPEND STEP TO HTML RESULT")
    def append_step_to_list(
        self,
        step_title: str,
        result: str,
        text: str | None = None,
        description: str | dict | list | None = "",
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
        ***| Description |***
        - ใช้ทุกครั้งที่ต้องการบันทึกผลการทำ action ลง HTML report — keyword ที่เรียกบ่อยที่สุด
        - ``description`` รับได้ทั้ง ``str`` (plain text), ``dict`` (JSON block), ``list`` (list items)
        - ``test_dir`` + ``screenshot=True`` ต้องส่งคู่กัน — ถ้าไม่มี ``test_dir`` จะไม่มีการ capture

        ***| Example |***
        | *`APPEND STEP TO HTML RESULT`* | *`Verify Response`* | *`PASS`* | *`description=${response['data']}`* |
        | *`APPEND STEP TO HTML RESULT`* | *`Login Screen`* | *`PASS`* | *`test_dir=${OUTPUT_DIR}/TC_001`* | *`screenshot=True`* |

        ***| Parameters |***
        - **`step_title`**: ชื่อ step ที่แสดงใน report
        - **`result`**: ``PASS`` / ``FAIL`` / ``INFO`` / ``WARNING``
        - **`text`** *(optional)*: ข้อความสั้นแสดงถัดจาก title
        - **`description`** *(optional)*: รายละเอียด (str/dict/list) → ถ้าไม่ส่ง: แสดงแค่ title + result
        - **`test_dir`** *(optional)*: path สำหรับบันทึก screenshot → ถ้าไม่ส่ง: ไม่ capture แม้ ``screenshot=True``
        - **`screenshot`** *(optional)*: ``True`` = capture screenshot อัตโนมัติ (default: ``False``)
        - **`attachment_path`** *(optional)*: path ของ file ที่ต้องการแนบใน report
        """
        return self._step_logger.append_step_to_list(
            step_title, result, text, description, test_dir, screenshot,
            attachment_path, description_is_html,
            step_type=step_type,
            http_status_code=http_status_code,
            http_method=http_method,
            diff_data=diff_data,
            schema_data=schema_data,
            api_data=api_data,
            preview_text=preview_text,
        )

    @keyword("APPEND STEP TITLE")
    def begin_phase(self, phase: str) -> None:
        """
        ***| Description |***
        - ใช้แบ่ง test case ออกเป็น phase ใหญ่ — แสดงเป็น section header ใน HTML report
        - เรียก ``APPEND STEP TITLE`` ใหม่จะ auto-close ``APPEND STEP SUB TITLE`` ที่เปิดอยู่
        - ``setup`` = สีฟ้า, ``execution`` = สีเขียว, ``teardown`` = สีเทา (ค่าอื่นได้ แต่ 3 นี้มี icon พิเศษ)

        ***| Example |***
        | *`APPEND STEP TITLE`* | *`setup`* |
        | *`APPEND STEP TITLE`* | *`execution`* |
        | *`APPEND STEP TITLE`* | *`teardown`* |

        ***| Parameters |***
        - **`phase`**: ชื่อ phase แนะนำ: ``'setup'`` / ``'execution'`` / ``'teardown'``
        """
        return self._step_logger.begin_phase(phase)

    @keyword("APPEND STEP SUB TITLE")
    def begin_step_group(self, group_name: str) -> None:
        """
        ***| Description |***
        - ใช้จัดกลุ่ม steps ภายใน phase — ปิดอัตโนมัติเมื่อเรียก ``APPEND STEP SUB TITLE`` หรือ ``APPEND STEP TITLE`` ครั้งถัดไป
        - ไม่ต้องปิดด้วย ``END STEP GROUP`` (ถูกลบออกแล้ว)

        ***| Example |***
        | *`APPEND STEP SUB TITLE`* | *`API Call`* |
        | *`APPEND STEP SUB TITLE`* | *`Verify Response`* |

        ***| Parameters |***
        - **`group_name`**: ชื่อกลุ่มที่แสดงใน report เช่น ``'API Call'``, ``'Verify Response'``
        """
        return self._step_logger.begin_step_group(group_name)

    @keyword("Capture Screenshot")
    def capture_screenshot(
        self,
        test_dir: str | None = None,
        description: str = "Screenshot captured",
        mode: str = "desktop",
        Current_Application: Any = None,
    ) -> tuple[str | None, str]:
        """
        ***| Description |***
        - Capture screenshot และบันทึกลง HTML report พร้อม timestamp
        - รองรับ: ``desktop`` (macOS/Windows), ``mobile`` (Android ADB / iOS xcrun), ``flutter`` (Current_Application)

        ***| Example |***
        | *`${path}`*  *`${desc}=`* | *`Capture Screenshot`* | *`${OUTPUT_DIR}/TC_001`* | *`After login`* |
        | *`APPEND STEP TO HTML RESULT`* | *`Screenshot`* | *`INFO`* | *`attachment_path=${path}`* |

        ***| Parameters |***
        - **`test_dir`** *(optional)*: path สำหรับบันทึก screenshot → ถ้าไม่ส่ง: ไม่บันทึกและไม่แสดงใน report
        - **`description`** *(optional)*: คำอธิบายใต้ screenshot (default: ``'Screenshot captured'``)
        - **`mode`** *(optional)*: ``'desktop'`` / ``'mobile'`` / ``'flutter'`` (default: ``'desktop'``)
        - **`Current_Application`** *(optional)*: object ของ app → จำเป็นเฉพาะ ``mode='flutter'``
        """
        return self._step_logger.capture_screenshot(test_dir, description, mode, Current_Application)

    @keyword("SET CURRENT TEST CASE ID")
    def set_current_test_case_id(self, test_case_id: str) -> None:
        """
        ***| Description |***
        - [Step 2/3] เรียกต้นทุก test case — steps ที่ตามมาจะถูก tag ด้วย ID นี้
        - ⚠️ ถ้าไม่เรียก: steps จาก TC ก่อนหน้าจะยังคงอยู่ใน current TC

        ***| Example |***
        | *`SET CURRENT TEST CASE ID`* | *`TC_001`* |

        ***| Parameters |***
        - **`test_case_id`**: ID ของ test case ปัจจุบัน เช่น ``TC_001`` — ต้องตรงกับ key ใน test_data.json
        """
        return self._step_logger.set_current_test_case_id(test_case_id)

    @keyword("ANALYZE REPORT ON TEST RESULT")
    def analyze_test_result(self, test_case: dict[str, Any], status_execute: tuple[str, str], execution_results: list[dict[str, Any]]) -> None:
        """
        ***| Description |***
        - เรียกท้าย test case เพื่อวิเคราะห์ผลรวมและอัปเดต PASS/FAIL ใน HTML report
        - ใช้ร่วมกับ ``TRY/EXCEPT`` เพื่อจับ error และส่ง status ที่ถูกต้อง

        ***| Example |***
        | ``TRY`` |
        |   *`${STATUS}`*  *`${MSG}=`* | *`EXECUTE RESULT`* | *`${TC}`* |
        | ``EXCEPT`` | ``AS`` | ``${err}`` |
        |   *`${STATUS}=`* | ``Set Variable`` | ``FAIL`` |
        | ``END`` |
        | *`ANALYZE REPORT ON TEST RESULT`* | *`${TC}`* | *`${STATUS}    ${MSG}`* | *`${EXEC_RESULTS}`* |

        ***| Parameters |***
        - **`test_case`**: dict ของ test case (จาก ``TEST_DATA['TEST_CASES'][n]``)
        - **`status_execute`**: tuple ``('PASS'|'FAIL', error_message)`` จาก ``EXECUTE RESULT``
        - **`execution_results`**: list ของ execution result dicts ที่สะสมมา
        """
        return self._step_logger.analyze_test_result(test_case, status_execute, execution_results)

    @keyword("Generate Execution Results From Steps")
    def generate_execution_results_from_steps(self, test_data: dict[str, Any]) -> list[dict[str, Any]]:
        """
        ***| Description |***
        - ใช้แทน ``ANALYZE REPORT ON TEST RESULT`` เมื่อไม่มี test_data.json (V2 format)
        - เลือก: ``ANALYZE REPORT ON TEST RESULT`` (V1 + test_data.json) หรือ ``Generate Execution Results From Steps`` (V2 ไม่มี test_data)

        ***| Example |***
        | *`${EXEC_RESULTS}=`* | *`Generate Execution Results From Steps`* | *`${TC_METADATA}`* |
        | *`Write Steps To HTML`* | *`${REPORT_PATH}`* | *`${STATUS}`* | *`${EXEC_RESULTS}`* |

        ***| Parameters |***
        - **`test_data`**: dict ที่มี test case metadata (ไม่จำเป็นต้องมี EXPECTED section)
        """
        return self._step_logger.generate_execution_results_from_steps(test_data)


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
        ***| Description |***
        - log request ก่อน — ใช้เมื่อต้องการ log request และ response เป็น step แยกกัน

        ***| Choose This When |***
        - ``APPEND STEP REQUEST HTML RESULT`` — log request ก่อน response มาทีหลัง ← ตัวนี้
        - ``Append Request and Response to HTML Report`` — side-by-side + HTTP method/status badge

        ***| Example |***
        | *`${REQ_ID}=`* | *`APPEND STEP REQUEST HTML RESULT`* | *`${URL}`* | *`POST`* | *`${HEADERS}`* | *`${BODY}`* | *`POST /orders`* |
        | *`APPEND STEP TO HTML RESULT`* | *`Response`* | *`PASS`* | *`description=${response}`* |

        ***| Parameters |***
        - **`url`**: URL ที่เรียก
        - **`method`**: HTTP method: ``GET`` / ``POST`` / ``PUT`` / ``DELETE`` / ``PATCH``
        - **`headers`**: dict ของ request headers (หรือ ``None``)
        - **`body`**: dict ของ request body (หรือ ``None``)
        - **`endpoint_name`**: ชื่อ endpoint ที่แสดงใน report เช่น ``'POST /orders'``
        - **`api_config`** *(optional)*: dict ของ api_endpoints.json
        - **`endpoint_key`** *(optional)*: key ใน api_config
        - **`mask_sensitive`** *(optional)*: ``True`` = ซ่อน authorization headers (default: ``False``)
        """
        return self._api_logger.append_step_request(url, method, headers, body, endpoint_name, api_config, endpoint_key, mask_sensitive)

    @keyword("Append Request and Response to HTML Report")
    def append_request_and_response(
        self,
        step_title: str,
        result: str,
        text: str = "",
        request_data: Any = None,
        response_data: Any = None,
        format_type: str = "json",
        actual_data_from: str | None = None,
        expected_data_from: str | None = None,
        test_dir: str | None = None,
        screenshot: bool = False,
        attachment_path: str | None = None,
        description_is_html: bool = False,
        http_method: str | None = None,
        http_status_code: str | None = None,
        url: str | None = None,
    ) -> str:
        """
        ***| Description |***
        - side-by-side layout พร้อม HTTP method/status badge — เหมาะสำหรับ manual API step
        ***| Choose This When |***
        - ``APPEND STEP REQUEST HTML RESULT`` — log request ก่อน response มาทีหลัง
        - ``Append Request and Response to HTML Report`` — side-by-side + HTTP badge ← ตัวนี้

        ***| Example |***
        | *`Append Request and Response to HTML Report`* | *`POST /orders`* | *`PASS`* | *`request_data=${body}`* | *`response_data=${res}`* | *`http_method=POST`* | *`http_status_code=201`* |

        ***| Parameters |***
        - **`step_title`**: ชื่อ step ใน report
        - **`result`**: ``PASS`` / ``FAIL`` / ``INFO`` / ``WARNING``
        - **`request_data`** *(optional)*: ข้อมูลฝั่งซ้าย (request body)
        - **`response_data`** *(optional)*: ข้อมูลฝั่งขวา (response body)
        - **`http_method`** *(optional)*: HTTP method สำหรับ badge เช่น ``'POST'``
        - **`http_status_code`** *(optional)*: status code สำหรับ badge เช่น ``'201 Created'``
        - **`url`** *(optional)*: URL ที่แสดงเป็น link ใน report
        """
        return self._api_logger.append_request_response_step(
            step_title, result, text, request_data, response_data, format_type,
            actual_data_from=actual_data_from, expected_data_from=expected_data_from,
            description_is_html=description_is_html,
            http_method=http_method, http_status_code=http_status_code, url=url,
        )

    @keyword("Compare Dict to Dict")
    def validate_dicts_of_dicts(
        self,
        actual_data: dict[str, Any],
        expected_data: dict[str, Any],
        step_title: str,
        actual_data_from: str | None = None,
        expected_data_from: str | None = None,
        ignore_fields: list[str] | str | None = None,
        ignore_paths: list[str] | str | None = None,
        ignore_none: bool = True,
        ignore_type: bool = False,
        ignore_case: bool = False,
        max_depth: int | None = None,
    ) -> None:
        """
        ***| Description |***
        - compare response dict กับ expected dict — บันทึก diff ใน HTML อัตโนมัติ
        - ⚠️ ลำดับ parameter สำคัญ: ``actual_data`` (param 1) = API response, ``expected_data`` (param 2) = test_data.json

        ***| Example |***
        | *`Compare Dict to Dict`* | *`${response['data']}`* | *`${TC['EXPECTED']['data']}`* | *`Verify Order Data`* |
        | *`Compare Dict to Dict`* | *`${response['data']}`* | *`${TC['EXPECTED']['data']}`* | *`Verify Order`* | *`ignore_fields=id,createdAt`* |

        ***| Parameters |***
        - **`actual_data`**: dict จาก API response (param 1 — actual)
        - **`expected_data`**: dict จาก test_data.json (param 2 — expected)
        - **`step_title`**: ชื่อ step ที่แสดงใน report
        - **`actual_data_from`** *(optional)*: label แสดง source ของ actual เช่น ``'API Response'``
        - **`expected_data_from`** *(optional)*: label แสดง source ของ expected เช่น ``'Test Data'``
        - **`ignore_fields`** *(optional)*: field names ที่ไม่ต้อง compare — รับ list หรือ comma-separated string เช่น ``"id,createdAt"``
        - **`ignore_paths`** *(optional)*: JSON paths ที่ไม่ต้อง compare — รับ list หรือ comma-separated string
        - **`ignore_none`** *(optional)*: ``True`` = ข้าม fields ที่เป็น ``None`` ใน expected (default: ``True``)
        - **`ignore_type`** *(optional)*: ``True`` = ไม่เช็ค type mismatch (default: ``False``)
        - **`ignore_case`** *(optional)*: ``True`` = case-insensitive string compare (default: ``False``)
        """
        return self._data_comparator.validate_dicts_of_dicts(actual_data, expected_data, step_title, actual_data_from, expected_data_from, ignore_fields, ignore_paths, ignore_none, ignore_type, ignore_case, max_depth)

    @keyword("Compare List of Dict to List of Dict")
    def validate_lists_of_lists(
        self,
        actual_data: list[Any],
        expected_data: list[Any],
        step_title: str,
        actual_data_from: str | None = None,
        expected_data_from: str | None = None,
        ignore_fields: list[str] | str | None = None,
        ignore_paths: list[str] | str | None = None,
        ignore_indexes: list[int] | str | None = None,
        ignore_none: bool = True,
        ignore_type: bool = False,
        ignore_case: bool = False,
        max_depth: int | None = None,
    ) -> None:
        """
        ***| Description |***
        - compare list ของ dict ทีละ index (index 0 vs 0, index 1 vs 1, ...) — เหมาะกับ array response
        - รองรับ ``ignore_indexes`` สำหรับข้าม index ที่มี dynamic data เช่น timestamp, ID

        ***| Example |***
        | *`Compare List of Dict to List of Dict`* | *`${response['orders']}`* | *`${TC['EXPECTED']['orders']}`* | *`Verify Orders List`* |
        | *`Compare List of Dict to List of Dict`* | *`${response['items']}`* | *`${TC['EXPECTED']['items']}`* | *`Verify Items`* | *`ignore_fields=id,createdAt`* | *`ignore_indexes=0,1`* |

        ***| Parameters |***
        - **`actual_data`**: list ของ dict จาก API response
        - **`expected_data`**: list ของ dict จาก test_data.json
        - **`step_title`**: ชื่อ step ที่แสดงใน report
        - **`ignore_fields`** *(optional)*: field names ที่ไม่ต้อง compare — รับ list หรือ comma-separated string เช่น ``"id,createdAt"``
        - **`ignore_paths`** *(optional)*: JSON paths ที่ไม่ต้อง compare — รับ list หรือ comma-separated string
        - **`ignore_indexes`** *(optional)*: index ที่ต้องการข้าม — รับ list หรือ comma-separated string เช่น ``"0,1,2"``
        - **`ignore_none`** *(optional)*: ``True`` = ข้าม fields ที่เป็น ``None`` (default: ``True``)
        """
        return self._data_comparator.validate_lists_of_lists(actual_data, expected_data, step_title, actual_data_from, expected_data_from, ignore_fields, ignore_paths, ignore_indexes, ignore_none, ignore_type, ignore_case, max_depth)

    @keyword("Compare Dict to List of Dict")
    def validate_dict_in_list(
        self,
        actual_data: dict[str, Any],
        expected_list: list[dict[str, Any]],
        step_title: str,
        actual_data_from: str | None = None,
        expected_data_from: str | None = None,
        match_by_key: str | None = None,
        ignore_fields: list[str] | str | None = None,
        ignore_paths: list[str] | str | None = None,
        ignore_none: bool = True,
        ignore_type: bool = False,
        ignore_case: bool = False,
        max_depth: int | None = None,
    ) -> None:
        """
        ***| Description |***
        - หา dict ที่ match ใน list แล้ว compare — เหมาะกับ search/filter API ที่ response คืนมา 1 item
        - ต่างจาก ``Compare List of Dict to List of Dict``: ``actual_data`` คือ dict เดียว ไม่ใช่ list

        ***| Example |***
        | *`Compare Dict to List of Dict`* | *`${response['data']}`* | *`${TC['EXPECTED']['orders']}`* | *`Verify Order`* | *`match_by_key=orderId`* |
        | *`Compare Dict to List of Dict`* | *`${actual}`* | *`${expected}`* | *`Verify`* | *`match_by_key=refNo`* | *`ignore_fields=id,createdAt,status`* |

        ***| Parameters |***
        - **`actual_data`**: dict เดียวจาก API response
        - **`expected_list`**: list ของ expected dicts ใน test_data.json
        - **`step_title`**: ชื่อ step ที่แสดงใน report
        - **`match_by_key`** *(optional)*: field name ที่ใช้หา match เช่น ``'orderId'`` → ถ้าไม่ส่ง: ใช้ exact match ทั้ง dict
        - **`ignore_fields`** *(optional)*: field names ที่ไม่ต้อง compare — รับ list หรือ comma-separated string เช่น ``"id,createdAt"``
        - **`ignore_paths`** *(optional)*: JSON paths ที่ไม่ต้อง compare — รับ list หรือ comma-separated string
        """
        return self._data_comparator.validate_dict_in_list(actual_data, expected_list, step_title, actual_data_from, expected_data_from, match_by_key, ignore_fields, ignore_paths, ignore_none, ignore_type, ignore_case, max_depth)

    @keyword("VALIDATE RESPONSE WITH HTML")
    def validate_response_with_html(
        self,
        response: dict[str, Any] | list | str,
        status_code: int | str,
        expected_response: dict[str, Any],
        step_title: str = "Validate API Response Status Code And Message",
    ) -> None:
        """
        ***| Description |***
        - shortcut check HTTP status code + message ใน step เดียว — แสดง HTTP status badge ใน report
        - ต่างจาก ``Compare Dict to Dict``: เน้น validate ``statusCode`` + ``message`` เป็นหลัก

        ***| Example |***
        | *`VALIDATE RESPONSE WITH HTML`* | *`${response}`* | *`${status_code}`* | *`{'statusCode': 200, 'message': 'success'}`* |
        | *`VALIDATE RESPONSE WITH HTML`* | *`${response}`* | *`${status_code}`* | *`${TC['EXPECTED']}`* | *`Verify POST /orders Response`* |

        ***| Parameters |***
        - **`response`**: response object, dict, list, หรือ string
        - **`status_code`**: HTTP status code ที่ได้รับ เช่น ``200``, ``201``, ``400``
        - **`expected_response`**: dict ของ expected เช่น ``{'statusCode': 200, 'message': 'success'}``
        - **`step_title`** *(optional)*: ชื่อ step (default: ``'Validate API Response Status Code And Message'``)
        """
        return self._data_comparator.validate_response_with_html(response, status_code, expected_response, step_title)

    @keyword("xCompare Images")
    def xcompare_images(
        self,
        source1: str,
        source2: str,
        threshold: float = 80,
        algorithm: str = "pixel",
        step_title: str = "Image Comparison",
        resize: bool | str = True,
    ) -> dict[str, Any]:
        """
        ***| Description |***
        - Alias ของ ``Compare Images`` — ทำงานเหมือนกันทุกประการ ต่างแค่ชื่อ (x prefix ตาม project convention)
        - เลือกใช้ ``Compare Images`` หรือ ``xCompare Images`` อันใดอันหนึ่งแล้วสม่ำเสมอตลอด suite

        ***| Example |***
        | *`xCompare Images`* | *`${actual_path}`* | *`${expected_path}`* |
        | *`xCompare Images`* | *`${actual_path}`* | *`${expected_path}`* | *`threshold=90`* |

        ***| Parameters |***
        - **`source1`**: path หรือ URL ของภาพ actual
        - **`source2`**: path หรือ URL ของภาพ expected
        - **`threshold`** *(optional)*: similarity ขั้นต่ำ 0–100 (default: ``80``)
        - **`algorithm`** *(optional)*: ``'pixel'`` / ``'histogram'`` / ``'template'`` / ``'orb'`` (default: ``'pixel'``)
        - **`step_title`** *(optional)*: ชื่อ step ใน report (default: ``'Image Comparison'``)
        - **`resize`** *(optional)*: ``True`` = auto-resize ก่อน compare (default: ``True``)
        """
        return self._image_processor.compare_images_and_log_to_report(source1, source2, threshold, algorithm, step_title, resize)

    @keyword("VALIDATE JSON SCHEMA")
    def validate_json_schema(
        self,
        data: dict[str, Any] | str,
        schema: dict[str, Any] | str,
        step_title: str = "Schema Validation",
        ignore_fields: list[str] | str | None = None,
    ) -> None:
        """
        ***| Description |***
        - validate ว่า response มี structure ตรงกับ JSON Schema — บันทึกผลใน HTML

        ***| Example |***
        | *`${schema}=`* | *`xJSON Read DATA JSON`* | *`${CURDIR}/schemas/order_schema.json`* |
        | *`VALIDATE JSON SCHEMA`* | *`${response['data']}`* | *`${schema}`* | *`Verify Order Schema`* |

        ***| Parameters |***
        - **`data`**: dict หรือ JSON string ที่ต้องการ validate
        - **`schema`**: dict หรือ JSON string ของ JSON Schema
        - **`step_title`** *(optional)*: ชื่อ step ใน report (default: ``'Schema Validation'``)
        - **`ignore_fields`** *(optional)*: list ของ field names ที่ไม่ต้อง validate → ถ้าไม่ส่ง: validate ทุก field
        """
        return self._schema_validator.validate_json_schema(data, schema, step_title, ignore_fields)
