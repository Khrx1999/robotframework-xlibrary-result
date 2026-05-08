# การติดตั้ง robotframework-xlibrary-result ใน wmos-automate

> Library สำหรับ generate HTML report ใน Robot Framework
> Author: Tassana Khrueawan · License: MIT

---

## 📦 ก่อนติดตั้ง — เตรียมตัว

ตรวจสอบว่ามี Python 3.9+ และ venv ของ wmos-automate พร้อม:

```bash
cd /path/to/wmos-automate
python --version    # ต้อง 3.9 ขึ้นไป (แนะนำ 3.11)

# ถ้ายังไม่มี venv:
python -m venv .venv
source .venv/bin/activate
```

---

## 🚀 ติดตั้ง — เลือก 1 ใน 2 วิธี

### วิธีที่ 1 — Wheel file (offline / ส่งให้ทาง Slack/Email)

```bash
# ติดตั้งจาก wheel file ที่ได้รับ
pip install ./robotframework_xlibrary_result-1.0.0-py3-none-any.whl

# (ตัวเลือก) ติดตั้งพร้อม optional features
pip install "./robotframework_xlibrary_result-1.0.0-py3-none-any.whl[schema,imaging]"
```

### วิธีที่ 2 — GitHub repo + tag

```bash
pip install git+https://github.com/Khrx1999/robotframework-xlibrary-result.git@v1.0.0
```

---

## ✅ Verify ว่าติดตั้งสำเร็จ

```bash
python -c "from robotframework_xlibrary_result import XLibraryResult, __version__; print(f'✓ v{__version__}')"
```

ผลลัพธ์ที่ถูกต้อง:
```
✓ v1.0.0
```

---

## 🤖 ใช้ใน Robot Framework — แค่เปลี่ยน Library import

### ที่ `automation/libraries/poc/xCommonKeyword.robot` (หรือไฟล์ที่ import library):

```robot
*** Settings ***
# เก่า:
# Library    ${CURDIR}/XLibraryResult.py

# ใหม่:
Library    robotframework_xlibrary_result.XLibraryResult
```

จากนั้น keywords ทั้งหมดที่ใช้อยู่เดิมจะใช้งานได้ต่อทันที — ไม่ต้องแก้ test file:

| Keyword | สถานะ |
|---|---|
| `Setup Generate HTML Report` | ✅ |
| `Write Steps To HTML` | ✅ |
| `APPEND STEP TO HTML RESULT` | ✅ |
| `APPEND STEP TITLE` / `APPEND STEP SUB TITLE` | ✅ |
| `SET CURRENT TEST CASE ID` | ✅ |
| `APPEND STEP REQUEST HTML RESULT` | ✅ |
| `Append Request and Response to HTML Report` | ✅ |
| `Compare Dict to Dict` / `Compare List of Dict to List of Dict` | ✅ |
| `VALIDATE RESPONSE WITH HTML` / `VALIDATE JSON SCHEMA` | ✅ |
| `xCompare Images` / `Capture Screenshot` | ✅ |
| `Generate Execution Results From Steps` | ✅ |
| `ANALYZE REPORT ON TEST RESULT` | ✅ |
| **`Load Report Config`** ⭐ ใหม่ | ✅ — มี 3 modes |

---

## ⚙️ Configuration — `Load Report Config` รองรับ 3 modes

```robot
# Mode 1 — Walk-up หา CONFIG/REPORT_CONFIG/report.yaml จากในโปรเจกต์ (แนะนำ)
${REPORT_CONFIG}    Load Report Config    ${SUITE SOURCE}

# Mode 2 — Explicit path
${REPORT_CONFIG}    Load Report Config    ${EXECDIR}/config/my-report.yaml

# Mode 3 — Bundled defaults (ใช้ค่า default ที่มาในแพ็กเกจ)
${REPORT_CONFIG}    Load Report Config
```

ตัวอย่าง YAML config สำหรับ wmos-automate (วางที่ `automation/CONFIG/REPORT_CONFIG/report.yaml`):

```yaml
project:
  name:     "SCB WMOS"
  logo:     "https://your-logo-url.com/logo.png"
  subtitle: "Enterprise Software Quality Management"

tool:
  name:         "XLibrary Result"
  abbreviation: "XR"
  version:      "v3.0.0"

footer:
  powered_by: "Powered by Robot Framework"
  copyright:  "© {year} SCB WMOS Team"

report:
  date_format: "%Y-%m-%d %H:%M:%S"
  auto_open:   true
  filename:    "test_result"
```

---

## 📋 (เพิ่ม) ใส่ใน requirements.txt ของ wmos-automate

```txt
# requirements.txt
robotframework>=6.0
robotframework-browser>=18.0
robotframework-requests>=0.9
robotframework-xlibrary-result==1.0.0    # ← เพิ่มบรรทัดนี้
# ... อื่นๆ ตามที่ใช้
```

> ถ้า install จาก GitHub แทน — บรรทัดให้เป็น:
> `robotframework-xlibrary-result @ git+https://github.com/Khrx1999/robotframework-xlibrary-result.git@v1.0.0`

---

## 🐛 Troubleshooting

### ปัญหา: `ModuleNotFoundError: No module named 'robotframework_xlibrary_result'`
- ตรวจว่า activate venv หรือยัง: `which python` ต้องชี้ไปที่ `.venv/bin/python`
- ตรวจว่าติดตั้งสำเร็จไหม: `pip show robotframework-xlibrary-result`

### ปัญหา: Robot บอก `No keyword 'Load Report Config' found`
- ตรวจว่า import library แล้ว: `Library    robotframework_xlibrary_result.XLibraryResult`
- ตรวจ version: `pip show robotframework-xlibrary-result` ต้อง `1.0.0` ขึ้นไป

### ปัญหา: HTML report เปิดมาแล้วเป็น blank
- ตรวจว่า bundled templates ติดมาด้วย:
  ```bash
  python -c "from pathlib import Path; import robotframework_xlibrary_result as p; print((Path(p.__file__).parent / 'templates' / 'base.html').exists())"
  ```
- ถ้าเป็น `False` — ติดตั้งใหม่ด้วย `pip install --force-reinstall`

---

## 📞 ติดต่อ

- **Author**: Tassana Khrueawan
- **Email**: Tassana.khr@gmail.com
- **Repository**: https://github.com/Khrx1999/robotframework-xlibrary-result
- **Issues**: https://github.com/Khrx1999/robotframework-xlibrary-result/issues

---

## 📜 License

MIT — ใช้งานได้ฟรีทั้งงาน commercial และ personal โดยไม่จำกัด
ดูรายละเอียดที่ [LICENSE](LICENSE)
