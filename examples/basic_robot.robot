*** Settings ***
Documentation     Minimal example showing how to consume robotframework-xlibrary-result
...               from a Robot Framework suite.
...
...               Run with:
...                   pip install robotframework-xlibrary-result
...                   robot examples/basic_robot.robot

Library           robotframework_xlibrary_result.XLibraryResult
Library           Collections

Suite Setup       Init Report
Suite Teardown    Finalise Report


*** Variables ***
${REPORT_PATH}    ${OUTPUT_DIR}/test_result.html
@{EXEC_RESULTS}   @{EMPTY}


*** Test Cases ***
TC01 — Append a passing step
    SET CURRENT TEST CASE ID    TC01
    APPEND STEP TITLE           execution
    APPEND STEP TO HTML RESULT
    ...    Sanity check
    ...    PASS
    ...    description=Library imported successfully.

TC02 — Append an info step with JSON description
    SET CURRENT TEST CASE ID    TC02
    APPEND STEP TITLE           execution
    ${PAYLOAD}=    Create Dictionary    name=robot    version=1.0    enabled=${True}
    APPEND STEP TO HTML RESULT
    ...    Inspect payload
    ...    INFO
    ...    description=${PAYLOAD}

TC03 — Compare two dicts (passes)
    SET CURRENT TEST CASE ID    TC03
    APPEND STEP TITLE           execution
    ${ACTUAL}=     Create Dictionary    status=ok    code=${200}
    ${EXPECTED}=   Create Dictionary    status=ok    code=${200}
    Compare Dict to Dict    ${ACTUAL}    ${EXPECTED}    Verify response


*** Keywords ***
Init Report
    [Documentation]    Bootstrap the HTML report. ``custom_library`` is the
    ...                XLibraryResult instance — Robot resolves it via the
    ...                Library import above.
    ${LIB}=        Get Library Instance    robotframework_xlibrary_result.XLibraryResult
    ${EMPTY}=      Create Dictionary
    Setup Generate HTML Report
    ...    ${LIB}
    ...    ${REPORT_PATH}
    ...    Basic Demo Suite
    ...    ${EMPTY}
    ...    ${EMPTY}
    ...    Robot Framework user
    ...    test_type=api

Finalise Report
    [Documentation]    Flush the accumulated steps to disk.
    Write Steps To HTML    ${REPORT_PATH}    PASS    ${EXEC_RESULTS}
