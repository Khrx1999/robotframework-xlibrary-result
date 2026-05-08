# -*- coding: utf-8 -*-
"""
modules/image_processor.py
---------------------------
Image processing / comparison extracted from XLibraryResult.py (~lines 2934-4330).

Class
-----
ImageProcessor
    Standalone class that loads, validates, compares images and renders a
    rich HTML step into the Robot Framework log via a caller-supplied
    *step_log_callback*.

Custom Exception
----------------
ImageDecodeError
    Raised when all available image decoders (PIL, OpenCV, imageio) fail
    to decode a given image source.

Usage
-----
The caller (typically XLibraryResult itself) passes ``step_log_callback`` so that
this module has no import dependency on XLibraryResult::

    from robotframework_xlibrary_result.modules.image_processor import ImageProcessor, ImageDecodeError

    processor = ImageProcessor(
        step_log_callback=self.append_step_to_list,
        get_base_directory_callback=self._get_base_directory,
    )
    result = processor.compare_images_and_log_to_report(source1, source2)
"""

from __future__ import annotations

import html as _html_module
import logging
import os
from datetime import datetime
from io import BytesIO
from typing import Any, Callable, Optional
from urllib.parse import urlparse

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFont, ImageFile
from robot.api.deco import keyword  # pyright: ignore[reportMissingImports]

from ..errors import ErrorMessages as EM, ImageComparisonError

ImageFile.LOAD_TRUNCATED_IMAGES = True

__all__ = ["ImageDecodeError", "ImageProcessor"]

# ---------------------------------------------------------------------------
# Optional dependencies
# ---------------------------------------------------------------------------

try:
    import cv2
    CV2_AVAILABLE = True
except ImportError:
    # Optional extra (`pip install robotframework-xlibrary-result[imaging]`).
    # Silent: callers gate usage with the CV2_AVAILABLE flag.
    CV2_AVAILABLE = False

try:
    import imageio.v3 as iio
    IMAGEIO_AVAILABLE = True
except ImportError:
    # Optional extra. Silent — caller gates usage with the IMAGEIO_AVAILABLE flag.
    IMAGEIO_AVAILABLE = False


# ---------------------------------------------------------------------------
# Custom exception
# ---------------------------------------------------------------------------

class ImageDecodeError(Exception):
    """Raised when all image decoders (PIL, OpenCV, imageio) fail."""
    pass


# ---------------------------------------------------------------------------
# ImageProcessor class
# ---------------------------------------------------------------------------

class ImageProcessor:
    """
    Handles image loading, validation, comparison, and HTML report generation.

    Both ``step_log_callback`` and ``get_base_directory_callback`` accept
    ``None``; when they are ``None`` the keyword still executes but does not
    append HTML steps and saves comparison images to the current working
    directory respectively.

    Args:
        step_log_callback:
            Callable that appends a step to the HTML report.  Signature
            mirrors ``XLibraryResult.append_step_to_list``.
        get_base_directory_callback:
            Zero-argument callable that returns the absolute path to the
            directory where ``images/`` sub-folder should be created.
            Mirrors ``XLibraryResult._get_base_directory``.
    """

    def __init__(self, step_log_callback: Callable[..., str] | None = None, get_base_directory_callback: Callable[[], str] | None = None) -> None:
        self._step_log_callback = step_log_callback
        self._get_base_dir_cb = get_base_directory_callback
        self.logger = logging.getLogger(self.__class__.__name__)

    # ------------------------------------------------------------------
    # Public keyword
    # ------------------------------------------------------------------

    @keyword("xCompare Images")
    def compare_images_and_log_to_report(
        self,
        source1: str,
        source2: str,
        threshold: float | None = None,
        algorithm: str | None = None,
        step_title: str | None = None,
        resize: bool | str = False,
    ) -> dict[str, Any]:
        """
        เปรียบเทียบภาพสองภาพและ append ผลลัพธ์ไปยัง HTML Report

        Images are automatically saved to Robot Framework's OUTPUT_DIR/images/
        (the results folder where log.html and report.html are generated)

        Args:
            source1 (str): URL หรือ file path ภาพแรก
            source2 (str): URL หรือ file path ภาพที่สอง
            threshold (float, optional): ค่าขีดความคล้ายคลึงขั้นต่ำ (0-100), default=95
            algorithm (str, optional): อัลกอริทึม (pixel/histogram/template/orb), default=pixel
                - pixel: Pixel-by-pixel comparison (ต้องการขนาดเท่ากัน)
                - histogram: Histogram correlation (ไม่ต้อง resize, เปรียบเทียบสีโดยรวม)
                - template: Template matching (ต้องการขนาดเท่ากัน, ใช้ correlation)
                - orb: ORB feature matching (ไม่ต้อง resize, scale-invariant)
            step_title (str, optional): ชื่อ step ที่จะแสดงใน report
            resize (bool, optional): True=resize รูปภาพให้เท่ากันก่อน compare
                                     (อิงตามรูปเล็กกว่า), False=ไม่ resize, default=False

        Returns:
            dict: ผลลัพธ์การเปรียบเทียบ พร้อม similarity %, is_pass, และ paths

        Example:
            | xCompare Images | ${url1} | ${url2} |
            | xCompare Images | ${url1} | ${url2} | threshold=90 |
            | xCompare Images | ${path1} | ${path2} | threshold=85 | algorithm=pixel | resize=${True} |
            | xCompare Images | ${path1} | ${path2} | threshold=90 | algorithm=histogram |
            | xCompare Images | ${path1} | ${path2} | threshold=80 | algorithm=orb |
        """
        try:
            # Default values
            if threshold is None:
                threshold = 95.0
            else:
                threshold = float(threshold)

            if algorithm is None:
                algorithm = 'pixel'
            else:
                algorithm = algorithm.lower()

            logging.info("=" * 80)
            logging.info(
                f"เริ่มการเปรียบเทียบภาพ (ImageProcessor - {algorithm.upper()} Algorithm)"
            )
            logging.info(f"  Source 1: {source1}")
            logging.info(f"  Source 2: {source2}")
            logging.info(f"  Algorithm: {algorithm.upper()}")
            logging.info(f"  Threshold: {threshold}%")
            logging.info("=" * 80)

            # Phase 1: Load images (auto-saves to OUTPUT_DIR/images/)
            img1_path, img1 = self._load_image(source1, 'source1')
            img2_path, img2 = self._load_image(source2, 'source2')

            original_size1 = img1.size
            original_size2 = img2.size

            # Phase 1.5: Optional resize
            resize_performed = False
            if resize:
                if isinstance(resize, str):
                    resize = resize.lower() in ('true', '1', 'yes', 'y')

                if resize and img1.size != img2.size:
                    target_width = min(img1.width, img2.width)
                    target_height = min(img1.height, img2.height)
                    target_size = (target_width, target_height)

                    logging.info(
                        f"Resizing images to match smaller size: {target_size}"
                    )
                    logging.info(f"  • Image 1: {original_size1} -> {target_size}")
                    logging.info(f"  • Image 2: {original_size2} -> {target_size}")

                    img1 = img1.resize(target_size, Image.LANCZOS)
                    img2 = img2.resize(target_size, Image.LANCZOS)
                    resize_performed = True
                    logging.info("✓ Images resized successfully")
                elif resize and img1.size == img2.size:
                    logging.info(
                        f"ℹImages already have same size: {img1.size} - no resize needed"
                    )

            # Phase 2: Calculate similarity
            if algorithm == 'histogram':
                similarity = self._calculate_histogram_similarity(img1, img2)
            elif algorithm == 'template':
                similarity = self._calculate_template_matching_similarity(img1, img2)
            elif algorithm == 'orb':
                similarity = self._calculate_orb_similarity(img1, img2)
            elif algorithm == 'pixel':
                similarity, _ = self._calculate_pixel_similarity(img1, img2)
            else:
                logging.warning(
                    f"Unknown algorithm '{algorithm}', falling back to Pixel"
                )
                similarity, _ = self._calculate_pixel_similarity(img1, img2)
                algorithm = 'pixel'

            # Phase 3: Generate side-by-side comparison image
            comparison_image_path = self._generate_comparison_image(img1, img2)

            is_pass = similarity >= threshold

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            result = {
                'timestamp': timestamp,
                'source1': source1,
                'source2': source2,
                'algorithm': algorithm,
                'threshold': threshold,
                'similarity': similarity,
                'is_pass': is_pass,
                'image1_path': img1_path,
                'image2_path': img2_path,
                'comparison_image_path': comparison_image_path,
                'original_size1': original_size1,
                'original_size2': original_size2,
                'compared_size': (
                    img1.size if img1.size == img2.size
                    else (min(img1.width, img2.width), min(img1.height, img2.height))
                ),
                'resize_performed': resize_performed,
                'resize_requested': bool(resize),
            }

            if not step_title:
                step_title = f"Compare Images: {algorithm.upper()}"

            status = "PASS" if is_pass else "FAIL"

            comparison_image_relative = comparison_image_path
            html_description = self._create_compact_comparison_html(
                result, comparison_image_relative
            )

            self._append_step(
                step_title=step_title,
                result=status,
                description=html_description,
            )

            logging.info("=" * 80)
            logging.info("ผลการเปรียบเทียบ:")
            logging.info(f"  • {algorithm.upper()} Similarity: {similarity}%")
            logging.info(f"  • Threshold: {threshold}%")
            logging.info(f"  • Result: {'✓ PASS' if is_pass else '✗ FAIL'}")
            if resize_performed:
                logging.info(
                    f"  • Resize: ✓ Performed "
                    f"({original_size1}, {original_size2} -> {img1.size})"
                )
            elif resize:
                logging.info("  • Resize: Not needed (images already same size)")
            logging.info(f"  • Comparison Image: {comparison_image_path}")
            logging.info("=" * 80)
            logging.info(f"✓ Image comparison logged to report: {status}")

            return result

        except Exception as e:
            logging.error(
                EM.IMAGE_COMPARE_FAILED.format(error=e), exc_info=True
            )

            error_html = f"""
            <div style="padding: 15px; border-left: 4px solid #ef4444; background: #fef2f2; border-radius: 4px;">
                <div style="display: flex; align-items: start;">
                    <span style="font-size: 24px; margin-right: 10px;">❌</span>
                    <div>
                        <p style="font-weight: bold; color: #991b1b; margin: 0 0 5px 0;">Error:</p>
                        <p style="font-family: monospace; font-size: 12px; color: #6b7280; margin: 0;">{_html_module.escape(str(e))}</p>
                    </div>
                </div>
            </div>
            """

            self._append_step(
                step_title="Compare Images (Failed)",
                result="FAIL",
                text=f"Error: {str(e)}",
                description=error_html,
            )

            raise

    # ------------------------------------------------------------------
    # Private helpers — callback delegation
    # ------------------------------------------------------------------

    def _append_step(
        self, step_title: str, result: str, description: str, text: str | None = None,
        screenshot: bool = False, attachment_path: str | None = None
    ) -> None:
        """Delegate step logging to the registered callback if available."""
        if self._step_log_callback is not None:
            self._step_log_callback(
                step_title=step_title,
                result=result,
                text=text,
                description=description,
                screenshot=screenshot,
                attachment_path=attachment_path,
                description_is_html=True,
            )

    def _get_base_directory(self) -> str:
        """
        Get base directory for saving images.

        Delegates to the registered ``get_base_directory_callback`` when
        available, otherwise falls back to the current working directory.

        Priority (same as XLibraryResult._get_base_directory):
        1. Registered callback (typically XLibraryResult._get_base_directory)
        2. ${OUTPUT DIR} from Robot Framework
        3. Current working directory (fallback)
        """
        if self._get_base_dir_cb is not None:
            return self._get_base_dir_cb()

        # Try Robot Framework ${OUTPUT DIR} — note the SPACE: this is the real
        # Robot variable name. The underscore form ${OUTPUT_DIR} does not exist
        # and silently returns None, which used to drop us into the cwd fallback.
        try:
            from robot.libraries.BuiltIn import BuiltIn  # pyright: ignore[reportMissingImports]
            output_dir = BuiltIn().get_variable_value('${OUTPUT DIR}')
            if output_dir:
                logging.info(f"✓ Using Robot Framework ${{OUTPUT DIR}}: {output_dir}")
                return output_dir
        except Exception:
            pass

        logging.warning(
            "⚠️  Using current working directory as fallback — "
            "this may create images in the wrong location!"
        )
        return os.getcwd()

    # ------------------------------------------------------------------
    # Private helpers — image decoding
    # ------------------------------------------------------------------

    def _convert_to_rgb(self, img: Image.Image) -> Image.Image:
        """
        Convert image to RGB mode with proper handling.
        - RGBA: Use white background for transparency
        - P (Palette): Convert to RGB
        - Others: Direct convert
        """
        if img.mode == 'RGB':
            return img
        elif img.mode == 'RGBA':
            background = Image.new('RGB', img.size, (255, 255, 255))
            background.paste(img, mask=img.split()[3])
            return background
        elif img.mode == 'P':
            return img.convert('RGB')
        else:
            return img.convert('RGB')

    def _is_black_image(self, img: Image.Image) -> bool:
        """
        Quick check if image contains only black pixels.

        Returns:
            bool: True if all pixels are black (0).
        """
        try:
            arr = np.array(img)
            return arr.sum() == 0
        except Exception as e:
            logging.warning(f"Cannot validate image pixels: {e}")
            return False

    def _validate_image_pixels(self, img: Image.Image, source_info: str = "") -> bool:
        """
        Validate that decoded image contains real pixel data.

        Raises:
            ValueError: If image is completely black.
        """
        arr = np.array(img)

        pixel_sum = int(arr.sum())
        mean_value = float(arr.mean())
        unique_values = len(np.unique(arr))
        non_zero = int(np.count_nonzero(arr))

        if pixel_sum == 0:
            msg = EM.IMAGE_ALL_BLACK
            if source_info:
                msg += f" [Source: {source_info}]"

            logging.error(msg)
            logging.error(f"  Array shape: {arr.shape}")
            logging.error(f"  Pixel sum: {pixel_sum}")
            logging.error(f"  Mean value: {mean_value:.2f}")
            logging.error(f"  Unique values: {unique_values}")
            logging.error(f"  Non-zero pixels: {non_zero}")

            raise ValueError(msg)

        logging.info(
            f"✓ Image validation passed: mean={mean_value:.2f}, unique={unique_values}"
        )
        return True

    def _raise_decode_error(self, source_type: str, errors: list[tuple[str, str]], source_info: str = "") -> None:
        """
        Raise detailed error when all decoders fail.

        Args:
            source_type: "bytes" or "file"
            errors     : List of (decoder_name, error_message) tuples
            source_info: Optional source description
        """
        msg = EM.IMAGE_DECODE_ALL_FAILED.format(source=source_info or source_type)
        msg += "\n\nAll decoders failed:\n"

        for decoder, error in errors:
            msg += f"  • {decoder}: {error}\n"

        msg += "\n💡 Possible causes:\n"
        msg += "  1. Corrupted JPEG file (invalid DCT coefficients)\n"
        msg += "  2. Unsupported JPEG variant (uncommon encoding)\n"
        msg += "  3. File permissions issue (cannot read file)\n"
        msg += "  4. Truncated file (incomplete download)\n"

        msg += "\n🔧 Suggested workarounds:\n"
        msg += "  1. Convert to PNG: `convert input.jpg output.png`\n"
        msg += "  2. Re-save with standard JPEG encoder\n"
        msg += "  3. Download from different source/CDN\n"
        msg += "  4. Install missing decoders:\n"
        msg += "     pip install opencv-python-headless imageio\n"

        logging.error(msg)
        raise ImageDecodeError(msg)

    def _decode_image_with_fallback(self, source: bytes | str, source_info: str = "") -> Image.Image:
        """
        Decode image using multiple decoders with fallback strategy.

        Decoder priority: PIL -> OpenCV -> imageio

        Args:
            source     : bytes (from URL) or str (file path)
            source_info: Description of source (for logging/errors)

        Returns:
            PIL.Image with decoded pixels

        Raises:
            ImageDecodeError: If all decoders fail
        """
        errors = []
        source_type = "bytes" if isinstance(source, bytes) else "file"

        # Layer 1: PIL decoder
        try:
            logging.info(f"Attempting PIL decoder for {source_type}...")

            if isinstance(source, bytes):
                img = Image.open(BytesIO(source))
            else:
                img = Image.open(source)

            img.load()

            if self._is_black_image(img):
                raise ValueError("PIL decoded successfully but all pixels are black")

            logging.info(f"✓ PIL decoder success ({img.mode}, {img.size})")
            return img

        except Exception as e:
            error_msg = str(e)
            errors.append(("PIL", error_msg))
            logging.warning(f"PIL decoder failed: {error_msg}")

        # Layer 2: OpenCV decoder
        if not CV2_AVAILABLE:
            logging.warning("OpenCV not available, skipping")
        else:
            try:
                logging.info(f"Attempting OpenCV decoder for {source_type}...")

                if isinstance(source, bytes):
                    nparr = np.frombuffer(source, np.uint8)
                    img_cv = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
                else:
                    img_cv = cv2.imread(source, cv2.IMREAD_COLOR)

                if img_cv is None:
                    raise ValueError("cv2 returned None (cannot decode)")

                img_rgb = cv2.cvtColor(img_cv, cv2.COLOR_BGR2RGB)
                img = Image.fromarray(img_rgb)

                if self._is_black_image(img):
                    raise ValueError("OpenCV decoded but all pixels are black")

                logging.info(f"✓ OpenCV decoder success ({img.mode}, {img.size})")
                return img

            except Exception as e:
                error_msg = str(e)
                errors.append(("OpenCV", error_msg))
                logging.warning(f"OpenCV decoder failed: {error_msg}")

        # Layer 3: imageio decoder
        if not IMAGEIO_AVAILABLE:
            logging.warning("imageio not available, skipping")
        else:
            try:
                logging.info(f"Attempting imageio decoder for {source_type}...")

                if isinstance(source, bytes):
                    img_array = iio.imread(BytesIO(source))
                else:
                    img_array = iio.imread(source)

                img = Image.fromarray(img_array)

                if self._is_black_image(img):
                    raise ValueError("imageio decoded but all pixels are black")

                logging.info(f"✓ imageio decoder success ({img.mode}, {img.size})")
                return img

            except Exception as e:
                error_msg = str(e)
                errors.append(("imageio", error_msg))
                logging.warning(f"imageio decoder failed: {error_msg}")

        # All decoders failed
        self._raise_decode_error(source_type, errors, source_info)

    def _is_url(self, source: str) -> bool:
        """ตรวจสอบว่า source เป็น URL หรือ file path"""
        try:
            parsed = urlparse(source)
            return parsed.scheme in ('http', 'https')
        except Exception:
            return False

    def _download_image_from_url(self, url: str, image_name: str) -> tuple[str, Image.Image]:
        """
        Download รูปจาก URL และเซฟใน Test Results/images/

        Args:
            url        : URL ของรูปภาพ
            image_name : ชื่อไฟล์สำหรับบันทึก

        Returns:
            tuple: (path ของรูปที่เซฟ, PIL Image object)
        """
        try:
            base_dir = self._get_base_directory()
            images_dir = os.path.join(base_dir, 'images')
            os.makedirs(images_dir, exist_ok=True)

            logging.info(f"Downloading image from: {url}")

            headers = {
                'User-Agent': (
                    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
                    'AppleWebKit/537.36 (KHTML, like Gecko) '
                    'Chrome/120.0.0.0 Safari/537.36'
                ),
                'Accept': (
                    'image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8'
                ),
                'Accept-Language': 'en-US,en;q=0.9,th;q=0.8',
                'Accept-Encoding': 'gzip, deflate, br',
                'Connection': 'keep-alive',
                'Cache-Control': 'no-cache, no-store, must-revalidate',
                'Pragma': 'no-cache',
            }

            response = requests.get(url, headers=headers, timeout=30, stream=True)
            response.raise_for_status()

            response.raw.decode_content = True
            content = response.raw.read()

            logging.info(
                f"  Response: {response.status_code} "
                f"{response.headers.get('Content-Type')}"
            )
            logging.info(f"  Size: {len(content):,} bytes")
            if 'X-Cache' in response.headers:
                logging.info(
                    f"  Cache: {response.headers.get('X-Cache')} "
                    f"(Age: {response.headers.get('Age', 'N/A')}s)"
                )

            img = self._decode_image_with_fallback(content, url)
            self._validate_image_pixels(img, url)
            img = self._convert_to_rgb(img)

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            filename = f"{image_name}_{timestamp}.png"
            save_path = os.path.join(images_dir, filename)
            img.save(save_path, 'PNG')

            logging.info(f"✓ Downloaded and saved: {filename}")
            return save_path, img

        except Exception as e:
            logging.error(EM.IMAGE_DOWNLOAD_FAILED.format(url=url))
            raise

    def _load_image_from_path(self, file_path: str, image_name: str) -> tuple[str, Image.Image]:
        """
        โหลดรูปจาก file path และ copy ไปยัง Test Results/images/

        Args:
            file_path  : ที่อยู่ของไฟล์รูปภาพต้นฉบับ
            image_name : ชื่อไฟล์สำหรับบันทึก

        Returns:
            tuple: (path ของรูปที่ copy, PIL Image object)
        """
        try:
            if not os.path.exists(file_path):
                raise FileNotFoundError(EM.IMAGE_FILE_NOT_FOUND.format(path=file_path))

            base_dir = self._get_base_directory()
            images_dir = os.path.join(base_dir, 'images')
            os.makedirs(images_dir, exist_ok=True)

            img = self._decode_image_with_fallback(file_path, file_path)
            self._validate_image_pixels(img, file_path)
            img = self._convert_to_rgb(img)

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            filename = f"{image_name}_{timestamp}.png"
            save_path = os.path.join(images_dir, filename)
            img.save(save_path, 'PNG')

            logging.info(f"✓ Loaded and copied: {filename}")
            return save_path, img

        except Exception as e:
            logging.error(EM.FILE_READ_FAILED.format(path=file_path))
            raise

    def _load_image(self, source: str, image_name: str) -> tuple[str, Image.Image]:
        """
        โหลดรูปจาก URL หรือ file path

        Returns:
            tuple: (save_path, PIL.Image object)
        """
        if self._is_url(source):
            return self._download_image_from_url(source, image_name)
        else:
            return self._load_image_from_path(source, image_name)

    # ------------------------------------------------------------------
    # Private helpers — similarity algorithms
    # ------------------------------------------------------------------

    def _calculate_histogram_similarity(self, img1: Image.Image, img2: Image.Image) -> float:
        """
        คำนวณ Histogram Correlation similarity (0-100%)
        เปรียบเทียบการกระจายของสีในภาพ (ไม่สนใจตำแหน่ง)

        Returns:
            float: similarity percentage
        """
        try:
            img1_cv = cv2.cvtColor(np.array(img1), cv2.COLOR_RGB2BGR)
            img2_cv = cv2.cvtColor(np.array(img2), cv2.COLOR_RGB2BGR)

            hist1 = [
                cv2.calcHist([img1_cv], [i], None, [256], [0, 256])
                for i in range(3)
            ]
            hist2 = [
                cv2.calcHist([img2_cv], [i], None, [256], [0, 256])
                for i in range(3)
            ]

            correlations = []
            for h1, h2 in zip(hist1, hist2):
                correlation = cv2.compareHist(h1, h2, cv2.HISTCMP_CORREL)
                correlations.append(correlation)

            avg_correlation = np.mean(correlations)
            similarity = (avg_correlation + 1) / 2 * 100

            return round(similarity, 2)

        except Exception as e:
            logging.error(EM.IMAGE_COMPARE_FAILED.format(error=e))
            raise

    def _calculate_template_matching_similarity(self, img1: Image.Image, img2: Image.Image) -> float:
        """
        คำนวณ Template Matching similarity (0-100%)
        ใช้ cv2.matchTemplate with normalized correlation

        Returns:
            float: similarity percentage
        """
        try:
            if img1.size != img2.size:
                target_size = (min(img1.width, img2.width), min(img1.height, img2.height))
                img1 = img1.resize(target_size, Image.LANCZOS)
                img2 = img2.resize(target_size, Image.LANCZOS)

            img1_gray = cv2.cvtColor(np.array(img1), cv2.COLOR_RGB2GRAY)
            img2_gray = cv2.cvtColor(np.array(img2), cv2.COLOR_RGB2GRAY)

            result = cv2.matchTemplate(img1_gray, img2_gray, cv2.TM_CCOEFF_NORMED)
            similarity = float(result[0, 0]) * 100

            return round(similarity, 2)

        except Exception as e:
            logging.error(EM.IMAGE_COMPARE_FAILED.format(error=e))
            raise

    def _calculate_orb_similarity(self, img1: Image.Image, img2: Image.Image) -> float:
        """
        คำนวณ ORB Feature Matching similarity (0-100%)
        หา keypoints และ descriptors แล้ว match กัน

        Returns:
            float: similarity percentage
        """
        try:
            img1_gray = cv2.cvtColor(np.array(img1), cv2.COLOR_RGB2GRAY)
            img2_gray = cv2.cvtColor(np.array(img2), cv2.COLOR_RGB2GRAY)

            orb = cv2.ORB_create(nfeatures=1000)

            kp1, des1 = orb.detectAndCompute(img1_gray, None)
            kp2, des2 = orb.detectAndCompute(img2_gray, None)

            if des1 is None or des2 is None:
                logging.warning("ORB: No features detected in one or both images")
                return 0.0

            bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
            matches = bf.match(des1, des2)
            matches = sorted(matches, key=lambda x: x.distance)

            threshold = 50  # Hamming distance threshold
            good_matches = [m for m in matches if m.distance < threshold]

            max_features = min(len(kp1), len(kp2))
            if max_features == 0:
                return 0.0

            similarity = (len(good_matches) / max_features) * 100

            return round(min(similarity, 100.0), 2)

        except Exception as e:
            logging.error(EM.IMAGE_COMPARE_FAILED.format(error=e))
            raise

    def _calculate_pixel_similarity(self, img1: Image.Image, img2: Image.Image) -> tuple[float, Any]:
        """
        คำนวณ pixel-by-pixel similarity (0-100%)

        Returns:
            tuple: (similarity, diff_array)
        """
        try:
            if img1.size != img2.size:
                target_size = (
                    min(img1.width, img2.width),
                    min(img1.height, img2.height),
                )
                img1 = img1.resize(target_size, Image.LANCZOS)
                img2 = img2.resize(target_size, Image.LANCZOS)

            img1_array = np.array(img1)
            img2_array = np.array(img2)

            diff = np.abs(img1_array - img2_array)
            max_diff = 255 * img1_array.size
            total_diff = np.sum(diff)
            similarity = (1 - (total_diff / max_diff)) * 100

            return round(similarity, 2), diff

        except Exception as e:
            logging.error(EM.IMAGE_COMPARE_FAILED.format(error=e))
            raise

    # ------------------------------------------------------------------
    # Private helpers — image generation
    # ------------------------------------------------------------------

    def _generate_comparison_image(self, img1: Image.Image, img2: Image.Image) -> str:
        """
        สร้างรูป side-by-side comparison (Source 1 | Source 2 | Diff)

        Returns:
            str: path ของรูป comparison ใน Test Results/images/
        """
        try:
            if img1.size != img2.size:
                target_size = (
                    min(img1.width, img2.width),
                    min(img1.height, img2.height),
                )
                img1_resized = img1.resize(target_size, Image.LANCZOS)
                img2_resized = img2.resize(target_size, Image.LANCZOS)
            else:
                img1_resized = img1
                img2_resized = img2

            arr1 = np.array(img1_resized)
            arr2 = np.array(img2_resized)
            diff = np.abs(arr1.astype(int) - arr2.astype(int))

            diff_amplified = np.clip(diff * 5, 0, 255).astype('uint8')

            diff_base = np.full_like(arr1, 128)
            diff_mask = diff_amplified > 10

            if len(arr1.shape) == 3:
                diff_mask = np.any(diff_mask, axis=2, keepdims=True)

            diff_visual = np.where(diff_mask, diff_amplified, diff_base)
            diff_img = Image.fromarray(diff_visual.astype('uint8'))

            width = img1_resized.width * 3
            height = img1_resized.height + 30

            result = Image.new('RGB', (width, height), (255, 255, 255))
            result.paste(img1_resized, (0, 30))
            result.paste(img2_resized, (img1_resized.width, 30))
            result.paste(diff_img, (img1_resized.width * 2, 30))

            draw = ImageDraw.Draw(result)
            try:
                font = ImageFont.truetype(
                    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 16
                )
            except Exception:
                font = ImageFont.load_default()

            draw.text(
                (img1_resized.width // 2 - 40, 5), "Source 1",
                fill=(0, 0, 0), font=font,
            )
            draw.text(
                (img1_resized.width + img1_resized.width // 2 - 40, 5), "Source 2",
                fill=(0, 0, 0), font=font,
            )
            draw.text(
                (img1_resized.width * 2 + img1_resized.width // 2 - 40, 5),
                "Difference", fill=(0, 0, 0), font=font,
            )

            base_dir = self._get_base_directory()
            images_dir = os.path.join(base_dir, 'images')
            os.makedirs(images_dir, exist_ok=True)

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"comparison_{timestamp}.png"
            save_path = os.path.join(images_dir, filename)
            result.save(save_path, 'PNG')

            logging.info(f"✓ Generated comparison image: {filename}")
            return save_path

        except Exception as e:
            logging.error(EM.IMAGE_COMPARE_FAILED.format(error=e))
            raise

    def _generate_resize_rows(self, result: dict[str, Any]) -> str:
        """
        สร้าง HTML rows สำหรับแสดงข้อมูลการ resize (ถ้ามี)

        Returns:
            str: HTML string ของ table rows หรือ empty string
        """
        if not result.get('resize_performed', False):
            return ""

        compared_size = result['compared_size']
        compared_width = compared_size[0]
        compared_height = compared_size[1]
        compared_pixels = compared_width * compared_height

        rows = []

        img1_resized = result['original_size1'] != compared_size
        img2_resized = result['original_size2'] != compared_size

        if img1_resized:
            rows.append(f"""
                        <tr style="border-bottom:1px solid var(--border);background:color-mix(in srgb, var(--warn) 10%, var(--card));">
                            <td style="padding:6px 8px;color:var(--warn-text);font-weight:500;">Resized 1</td>
                            <td style="text-align:right;padding:6px 8px;color:var(--warn-text);">{compared_width:,}</td>
                            <td style="text-align:right;padding:6px 8px;color:var(--warn-text);">{compared_height:,}</td>
                            <td style="text-align:right;padding:6px 8px;color:var(--warn-text);">{compared_pixels:,}</td>
                        </tr>""")

        if img2_resized:
            rows.append(f"""
                        <tr style="border-bottom:1px solid var(--border);background:color-mix(in srgb, var(--warn) 10%, var(--card));">
                            <td style="padding:6px 8px;color:var(--warn-text);font-weight:500;">Resized 2</td>
                            <td style="text-align:right;padding:6px 8px;color:var(--warn-text);">{compared_width:,}</td>
                            <td style="text-align:right;padding:6px 8px;color:var(--warn-text);">{compared_height:,}</td>
                            <td style="text-align:right;padding:6px 8px;color:var(--warn-text);">{compared_pixels:,}</td>
                        </tr>""")

        return "".join(rows)

    # ------------------------------------------------------------------
    # Private helpers — HTML generation
    # ------------------------------------------------------------------

    def _create_compact_comparison_html(self, result: dict[str, Any], comparison_image_relative_path: str) -> str:
        """
        สร้าง HTML แบบกระทัดรัด พร้อมแสดงรูป inline (Clean Minimalist Design)

        Args:
            result: ผลลัพธ์การเปรียบเทียบ
            comparison_image_relative_path: relative path ของรูป comparison

        Returns:
            str: HTML string
        """
        width = result['compared_size'][0]
        height = result['compared_size'][1]
        total_pixels = width * height

        comparison_image_filename = os.path.basename(comparison_image_relative_path)
        comparison_image_fixed_path = f"images/{comparison_image_filename}"

        # Source images live at their original paths — use file:/// so the
        # browser can load them directly without copying them into the report.
        def _to_file_url(path: str) -> str:
            p = path.replace('\\', '/')
            if p.startswith('http://') or p.startswith('https://'):
                return p
            return f"file:///{p.lstrip('/')}"

        source1_path = _to_file_url(result['image1_path'])
        source2_path = _to_file_url(result['image2_path'])

        # Sanitize for embedding into HTML attributes and JS string literals.
        # - HTML attribute context: use html.escape (handles &, <, >, ", ')
        # - JS string context (inside <script>): use json.dumps which produces
        #   a properly-quoted JS string and escapes all chars that could break
        #   out of the string or the <script> tag.
        # Without this, paths containing quotes/angle brackets break the modal
        # AND open XSS vectors via attacker-controlled file paths.
        import json as _json
        s1_html = _html_module.escape(source1_path, quote=True)
        s2_html = _html_module.escape(source2_path, quote=True)
        cmp_html = _html_module.escape(comparison_image_fixed_path, quote=True)
        s1_js = _json.dumps(source1_path)  # includes surrounding quotes
        s2_js = _json.dumps(source2_path)
        cmp_js = _json.dumps(comparison_image_fixed_path)

        # Sanitize raw paths from result dict (used in tooltips & filenames)
        result_source1_safe = _html_module.escape(str(result['source1']), quote=True)
        result_source2_safe = _html_module.escape(str(result['source2']), quote=True)
        source1_basename = _html_module.escape(os.path.basename(str(result['source1'])), quote=True)
        source2_basename = _html_module.escape(os.path.basename(str(result['source2'])), quote=True)

        comparison_id = result['timestamp']

        html = f"""
        <div style="margin:0.75rem 0;background:var(--card);border:1px solid var(--border);border-radius:var(--radius-lg);overflow:hidden;font-size:12px;">

            <!-- Comparison Image -->
            <div style="padding:0.75rem;background:var(--card);">
                <div style="position:relative;">
                    <img src="{cmp_html}"
                         alt="Image Comparison"
                         onclick="openImageModal_{comparison_id}(2)"
                         style="width:100%;height:auto;display:block;border-radius:var(--radius);border:1px solid var(--border);cursor:pointer;transition:opacity 0.15s;"
                         onmouseover="this.style.opacity='0.85'"
                         onmouseout="this.style.opacity='1'"
                         onerror="this.onerror=null;this.outerHTML='<div style=&quot;padding:2rem;background:var(--muted);border:2px dashed var(--border);border-radius:var(--radius);color:var(--muted-foreground);font-size:13px;text-align:center;&quot;>Image not found<br><code style=&quot;font-size:10px;word-break:break-all&quot;>{cmp_html}</code></div>'">
                    <div style="position:absolute;bottom:8px;right:8px;background:rgba(0,0,0,0.65);color:#fff;padding:3px 8px;border-radius:4px;font-size:10px;pointer-events:none;">Click to enlarge</div>
                </div>
            </div>

            <!-- Image Modal -->
            <div id="imageModal_{comparison_id}" style="display: none; position: fixed; z-index: 9999; left: 0; top: 0; width: 100%; height: 100%; background: rgba(0,0,0,0.95); backdrop-filter: blur(5px);">
                <!-- Close Button -->
                <span onclick="closeImageModal_{comparison_id}()" style="position: absolute; top: 20px; right: 40px; color: white; font-size: 40px; font-weight: bold; cursor: pointer; z-index: 10000; transition: color 0.2s;" onmouseover="this.style.color='#ef4444'" onmouseout="this.style.color='white'">&times;</span>

                <!-- Previous Button -->
                <button onclick="changeImage_{comparison_id}(-1)" style="position: absolute; left: 20px; top: 50%; transform: translateY(-50%); background: rgba(255,255,255,0.2); border: none; color: white; font-size: 24px; padding: 12px 20px; border-radius: 8px; cursor: pointer; z-index: 10000; transition: background 0.2s;" onmouseover="this.style.background='rgba(255,255,255,0.3)'" onmouseout="this.style.background='rgba(255,255,255,0.2)'">&#10094;</button>

                <!-- Next Button -->
                <button onclick="changeImage_{comparison_id}(1)" style="position: absolute; right: 20px; top: 50%; transform: translateY(-50%); background: rgba(255,255,255,0.2); border: none; color: white; font-size: 24px; padding: 12px 20px; border-radius: 8px; cursor: pointer; z-index: 10000; transition: background 0.2s;" onmouseover="this.style.background='rgba(255,255,255,0.3)'" onmouseout="this.style.background='rgba(255,255,255,0.2)'">&#10095;</button>

                <!-- Zoom Controls -->
                <div style="position: absolute; top: 20px; left: 40px; display: flex; gap: 8px; align-items: center; z-index: 10000;">
                    <button onclick="zoomIn_{comparison_id}()" style="background: rgba(255,255,255,0.2); border: none; color: white; font-size: 20px; width: 40px; height: 40px; border-radius: 8px; cursor: pointer; transition: background 0.2s; display: flex; align-items: center; justify-content: center;" onmouseover="this.style.background='rgba(255,255,255,0.3)'" onmouseout="this.style.background='rgba(255,255,255,0.2)'" title="Zoom In (+)">+</button>
                    <button onclick="zoomOut_{comparison_id}()" style="background: rgba(255,255,255,0.2); border: none; color: white; font-size: 20px; width: 40px; height: 40px; border-radius: 8px; cursor: pointer; transition: background 0.2s; display: flex; align-items: center; justify-content: center;" onmouseover="this.style.background='rgba(255,255,255,0.3)'" onmouseout="this.style.background='rgba(255,255,255,0.2)'" title="Zoom Out (-)">−</button>
                    <button onclick="resetZoom_{comparison_id}()" style="background: rgba(255,255,255,0.2); border: none; color: white; font-size: 12px; padding: 10px 16px; border-radius: 8px; cursor: pointer; transition: background 0.2s; font-weight: 600;" onmouseover="this.style.background='rgba(255,255,255,0.3)'" onmouseout="this.style.background='rgba(255,255,255,0.2)'" title="Reset Zoom (R)">Reset</button>
                    <div id="zoomLevel_{comparison_id}" style="background: rgba(255,255,255,0.2); color: white; padding: 10px 16px; border-radius: 8px; font-size: 12px; font-weight: 600; min-width: 60px; text-align: center;">100%</div>
                </div>

                <!-- Image Container with Pan Support -->
                <div id="imageContainer_{comparison_id}" style="display: flex; flex-direction: column; align-items: center; justify-content: center; height: 100%; padding: 60px 80px; overflow: hidden; cursor: grab;">
                    <img id="modalImage_{comparison_id}" src="" style="max-width: 90%; max-height: 85vh; object-fit: contain; border-radius: 8px; box-shadow: 0 8px 32px rgba(0,0,0,0.5); transition: transform 0.3s ease; user-select: none;">
                    <div id="modalCaption_{comparison_id}" style="color: white; font-size: 16px; margin-top: 16px; text-align: center; font-weight: 500;"></div>
                    <div style="color: #9ca3af; font-size: 12px; margin-top: 8px;">Use ← → arrow keys to navigate • Press ESC to close • Mouse wheel or +/- to zoom</div>
                </div>
            </div>

            <script>
            (function() {{
                // src values use json.dumps output (s1_js, s2_js, cmp_js)
                // which produces a properly-escaped JS string literal —
                // safe even if path contains quotes or </script> sequences.
                const images_{comparison_id} = [
                    {{ src: {s1_js}, caption: "Source 1 - {result['original_size1'][0]}×{result['original_size1'][1]} px" }},
                    {{ src: {s2_js}, caption: "Source 2 - {result['original_size2'][0]}×{result['original_size2'][1]} px" }},
                    {{ src: {cmp_js}, caption: "Comparison - Similarity: {result['similarity']}%" }}
                ];
                let currentIndex_{comparison_id} = 0;

                let currentZoom_{comparison_id} = 1;
                let panX_{comparison_id} = 0;
                let panY_{comparison_id} = 0;
                let isDragging_{comparison_id} = false;
                let dragStartX_{comparison_id} = 0;
                let dragStartY_{comparison_id} = 0;
                const zoomStep_{comparison_id} = 0.25;
                const minZoom_{comparison_id} = 0.5;
                const maxZoom_{comparison_id} = 5;

                function updateTransform_{comparison_id}() {{
                    const img = document.getElementById('modalImage_{comparison_id}');
                    img.style.transform = `scale(${{currentZoom_{comparison_id}}}) translate(${{panX_{comparison_id}}}px, ${{panY_{comparison_id}}}px)`;
                    const zoomDisplay = document.getElementById('zoomLevel_{comparison_id}');
                    zoomDisplay.textContent = Math.round(currentZoom_{comparison_id} * 100) + '%';
                    const container = document.getElementById('imageContainer_{comparison_id}');
                    container.style.cursor = currentZoom_{comparison_id} > 1 ? 'grab' : 'default';
                    if (isDragging_{comparison_id}) container.style.cursor = 'grabbing';
                }}

                window.zoomIn_{comparison_id} = function() {{
                    if (currentZoom_{comparison_id} < maxZoom_{comparison_id}) {{
                        currentZoom_{comparison_id} += zoomStep_{comparison_id};
                        updateTransform_{comparison_id}();
                    }}
                }};

                window.zoomOut_{comparison_id} = function() {{
                    if (currentZoom_{comparison_id} > minZoom_{comparison_id}) {{
                        currentZoom_{comparison_id} -= zoomStep_{comparison_id};
                        if (currentZoom_{comparison_id} <= 1) {{
                            currentZoom_{comparison_id} = 1;
                            panX_{comparison_id} = 0;
                            panY_{comparison_id} = 0;
                        }}
                        updateTransform_{comparison_id}();
                    }}
                }};

                window.resetZoom_{comparison_id} = function() {{
                    currentZoom_{comparison_id} = 1;
                    panX_{comparison_id} = 0;
                    panY_{comparison_id} = 0;
                    updateTransform_{comparison_id}();
                }};

                window.openImageModal_{comparison_id} = function(index) {{
                    currentIndex_{comparison_id} = index;
                    const modal = document.getElementById('imageModal_{comparison_id}');
                    const img = document.getElementById('modalImage_{comparison_id}');
                    const caption = document.getElementById('modalCaption_{comparison_id}');
                    modal.style.display = 'block';
                    img.src = images_{comparison_id}[index].src;
                    caption.textContent = images_{comparison_id}[index].caption;
                    document.body.style.overflow = 'hidden';
                    resetZoom_{comparison_id}();
                }};

                window.closeImageModal_{comparison_id} = function() {{
                    document.getElementById('imageModal_{comparison_id}').style.display = 'none';
                    document.body.style.overflow = 'auto';
                    resetZoom_{comparison_id}();
                }};

                window.changeImage_{comparison_id} = function(direction) {{
                    currentIndex_{comparison_id} += direction;
                    if (currentIndex_{comparison_id} < 0) currentIndex_{comparison_id} = images_{comparison_id}.length - 1;
                    if (currentIndex_{comparison_id} >= images_{comparison_id}.length) currentIndex_{comparison_id} = 0;
                    const img = document.getElementById('modalImage_{comparison_id}');
                    const caption = document.getElementById('modalCaption_{comparison_id}');
                    img.style.opacity = '0';
                    setTimeout(() => {{
                        img.src = images_{comparison_id}[currentIndex_{comparison_id}].src;
                        caption.textContent = images_{comparison_id}[currentIndex_{comparison_id}].caption;
                        img.style.opacity = '1';
                        resetZoom_{comparison_id}();
                    }}, 150);
                }};

                const img_{comparison_id} = document.getElementById('modalImage_{comparison_id}');
                img_{comparison_id}.addEventListener('wheel', function(e) {{
                    e.preventDefault();
                    if (e.deltaY < 0) {{ zoomIn_{comparison_id}(); }} else {{ zoomOut_{comparison_id}(); }}
                }}, {{ passive: false }});

                const container_{comparison_id} = document.getElementById('imageContainer_{comparison_id}');
                container_{comparison_id}.addEventListener('mousedown', function(e) {{
                    if (currentZoom_{comparison_id} > 1) {{
                        isDragging_{comparison_id} = true;
                        dragStartX_{comparison_id} = e.clientX - panX_{comparison_id};
                        dragStartY_{comparison_id} = e.clientY - panY_{comparison_id};
                        container_{comparison_id}.style.cursor = 'grabbing';
                        e.preventDefault();
                    }}
                }});
                document.addEventListener('mousemove', function(e) {{
                    if (isDragging_{comparison_id}) {{
                        panX_{comparison_id} = e.clientX - dragStartX_{comparison_id};
                        panY_{comparison_id} = e.clientY - dragStartY_{comparison_id};
                        updateTransform_{comparison_id}();
                    }}
                }});
                document.addEventListener('mouseup', function() {{
                    if (isDragging_{comparison_id}) {{
                        isDragging_{comparison_id} = false;
                        updateTransform_{comparison_id}();
                    }}
                }});
                document.addEventListener('keydown', function(e) {{
                    const modal = document.getElementById('imageModal_{comparison_id}');
                    if (modal.style.display === 'block') {{
                        if (e.key === 'Escape') closeImageModal_{comparison_id}();
                        if (e.key === 'ArrowLeft') changeImage_{comparison_id}(-1);
                        if (e.key === 'ArrowRight') changeImage_{comparison_id}(1);
                        if (e.key === '+' || e.key === '=') zoomIn_{comparison_id}();
                        if (e.key === '-' || e.key === '_') zoomOut_{comparison_id}();
                        if (e.key === 'r' || e.key === 'R') resetZoom_{comparison_id}();
                    }}
                }});
                document.getElementById('imageModal_{comparison_id}').addEventListener('click', function(e) {{
                    if (e.target === this) closeImageModal_{comparison_id}();
                }});
            }})();
            </script>

            <!-- Dimensions table -->
            <div style="padding:0 1rem 0.75rem;">
                <table style="width:100%;border-collapse:collapse;font-size:12px;">
                    <thead>
                        <tr style="border-bottom:2px solid var(--border);">
                            <th style="text-align:left;padding:6px 8px;font-weight:600;color:var(--muted-foreground);">Image</th>
                            <th style="text-align:right;padding:6px 8px;font-weight:600;color:var(--muted-foreground);">Width</th>
                            <th style="text-align:right;padding:6px 8px;font-weight:600;color:var(--muted-foreground);">Height</th>
                            <th style="text-align:right;padding:6px 8px;font-weight:600;color:var(--muted-foreground);">Pixels</th>
                        </tr>
                    </thead>
                    <tbody>
                        <tr style="border-bottom:1px solid var(--border);">
                            <td style="padding:6px 8px;color:var(--foreground);">Original 1</td>
                            <td style="text-align:right;padding:6px 8px;color:var(--muted-foreground);">{result['original_size1'][0]:,}</td>
                            <td style="text-align:right;padding:6px 8px;color:var(--muted-foreground);">{result['original_size1'][1]:,}</td>
                            <td style="text-align:right;padding:6px 8px;color:var(--muted-foreground);">{result['original_size1'][0] * result['original_size1'][1]:,}</td>
                        </tr>
                        <tr style="border-bottom:1px solid var(--border);">
                            <td style="padding:6px 8px;color:var(--foreground);">Original 2</td>
                            <td style="text-align:right;padding:6px 8px;color:var(--muted-foreground);">{result['original_size2'][0]:,}</td>
                            <td style="text-align:right;padding:6px 8px;color:var(--muted-foreground);">{result['original_size2'][1]:,}</td>
                            <td style="text-align:right;padding:6px 8px;color:var(--muted-foreground);">{result['original_size2'][0] * result['original_size2'][1]:,}</td>
                        </tr>
                        {self._generate_resize_rows(result)}
                        <tr style="background:var(--muted);">
                            <td style="padding:6px 8px;color:var(--foreground);font-weight:600;">Compared</td>
                            <td style="text-align:right;padding:6px 8px;color:var(--foreground);font-weight:600;">{width:,}</td>
                            <td style="text-align:right;padding:6px 8px;color:var(--foreground);font-weight:600;">{height:,}</td>
                            <td style="text-align:right;padding:6px 8px;color:var(--foreground);font-weight:600;">{total_pixels:,}</td>
                        </tr>
                    </tbody>
                </table>
            </div>

            <!-- Source paths (filename only, full path in title tooltip) -->
            <div style="padding:0.5rem 1rem;border-top:1px solid var(--border);font-size:10px;color:var(--muted-foreground);">
                <span title="{result_source1_safe}">{source1_basename}</span>
                <span style="margin:0 0.25rem;opacity:0.4;">&#8594;</span>
                <span title="{result_source2_safe}">{source2_basename}</span>
            </div>
        </div>
        """

        return html

    def _create_image_comparison_html(self, result: dict[str, Any]) -> str:
        """
        สร้าง HTML description สำหรับ Image Comparison (Tailwind CSS Style)

        Args:
            result (dict): ผลลัพธ์การเปรียบเทียบ

        Returns:
            str: HTML string (Tailwind CSS)
        """
        if result['is_pass']:
            status_badge_class = "bg-green-100 text-green-800 border-green-300"
            status_icon = "✓"
            status_text = "PASS"
        else:
            status_badge_class = "bg-red-100 text-red-800 border-red-300"
            status_icon = "✗"
            status_text = "FAIL"

        metrics_section = ""
        if result['algorithm'] == 'combined':
            metrics_section = f"""
            <div class="mt-6">
                <h6 class="text-sm font-medium text-gray-900 mb-3">Individual Metrics</h6>
                <div class="grid grid-cols-1 md:grid-cols-3 gap-4">
                    <div class="rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
                        <div class="text-sm font-medium text-gray-500 mb-1">pHash Similarity</div>
                        <div class="text-3xl font-bold tracking-tight text-gray-900">{result['details']['phash']}%</div>
                        <div class="text-xs text-gray-400 mt-1">Perceptual Hash</div>
                    </div>
                    <div class="rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
                        <div class="text-sm font-medium text-gray-500 mb-1">SSIM Similarity</div>
                        <div class="text-3xl font-bold tracking-tight text-gray-900">{result['details']['ssim']}%</div>
                        <div class="text-xs text-gray-400 mt-1">Structural Similarity</div>
                    </div>
                    <div class="rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
                        <div class="text-sm font-medium text-gray-500 mb-1">Pixel Similarity</div>
                        <div class="text-3xl font-bold tracking-tight text-gray-900">{result['details']['pixel']}%</div>
                        <div class="text-xs text-gray-400 mt-1">Pixel-by-Pixel</div>
                    </div>
                </div>
            </div>
            """

        html = f"""
        <div class="mt-6">
            <!-- Header Section -->
            <div class="bg-white border border-gray-200 p-5 rounded-lg mb-6">
                <div class="flex items-center justify-between">
                    <div>
                        <h5 class="text-lg font-semibold tracking-tight text-gray-900">Image Comparison Report</h5>
                        <p class="text-sm text-gray-500 mt-1">Algorithm: <span class="font-medium text-gray-700 uppercase">{result['algorithm']}</span></p>
                    </div>
                    <div class="text-right">
                        <div class="text-3xl font-bold tracking-tight text-gray-900">{result['similarity']}%</div>
                        <div class="text-xs text-gray-500">Similarity Score</div>
                    </div>
                </div>
            </div>

            <!-- Result Badge -->
            <div class="inline-flex items-center px-4 py-2 border {status_badge_class} rounded-full font-semibold text-sm mb-6">
                {status_icon} {status_text}
            </div>

            {metrics_section}

            <!-- Details -->
            <div class="mt-4">
                <ul class="text-xs text-gray-500 mt-2 ml-4 list-disc">
                    <li>Side-by-side comparison of both images</li>
                    <li>Highlighted differences (in red overlay)</li>
                    <li>Pixel-level variance visualization</li>
                </ul>
            </div>

            <!-- Metadata Footer -->
            <div class="mt-6 pt-4 border-t border-gray-200">
                <div class="flex flex-wrap items-center justify-between text-xs text-gray-500">
                    <div class="flex items-center space-x-4">
                        <span>🕒 Timestamp: {result['timestamp']}</span>
                    </div>
                    <div>
                        <span class="bg-gray-100 px-2 py-1 rounded">ImageCompareLibrary v1.1</span>
                    </div>
                </div>
            </div>
        </div>
        """

        return html
