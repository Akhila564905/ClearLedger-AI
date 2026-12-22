"""Document text extraction layer for ClearLedger AI.

Uses:
- PyMuPDF (``fitz``) to extract embedded text from text-based PDFs.
- Tesseract OCR (via ``pytesseract`` + Pillow) for uploaded images and as a
  fallback when a PDF contains little or no embedded text (e.g., scanned PDFs).

Note: Tesseract OCR is a machine-learning-based optical character recognition
engine. It is distinct from the rule-based parser in ``parser.py`` and does not
use an LLM or generative AI.
"""

from __future__ import annotations

import io
import os
import shutil
from pathlib import Path
from typing import Optional

from PIL import Image, ImageOps, UnidentifiedImageError

from src.models import (
    ExtractionResult,
    METHOD_NONE,
    METHOD_OCR_IMAGE,
    METHOD_OCR_PDF,
    METHOD_PDF_TEXT,
)

# File validation limits
ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg"}
MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_PDF_PAGES = 15

# Threshold below which embedded PDF text is treated as insufficient / scanned
MIN_EMBEDDED_TEXT_CHARS = 40
OCR_RENDER_DPI = 220

__all__ = [
    "ALLOWED_EXTENSIONS",
    "MAX_FILE_SIZE_BYTES",
    "MAX_PDF_PAGES",
    "MIN_EMBEDDED_TEXT_CHARS",
    "OCR_RENDER_DPI",
    "check_tesseract_available",
    "extract_text_from_document",
    "find_tesseract_executable",
    "render_document_preview",
    "validate_uploaded_file",
]


def find_tesseract_executable() -> Optional[str]:
    """Locate the Tesseract OCR binary if installed on the system."""
    env_cmd = os.environ.get("TESSERACT_CMD", "").strip()
    if env_cmd and os.path.isfile(env_cmd):
        return env_cmd

    on_path = shutil.which("tesseract")
    if on_path:
        return on_path

    # Common Windows installation paths
    candidates = [
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"),
        os.path.expandvars(r"%LOCALAPPDATA%\Tesseract-OCR\tesseract.exe"),
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def check_tesseract_available() -> tuple[bool, str]:
    """Check whether both ``pytesseract`` and the Tesseract binary are usable."""
    try:
        import pytesseract  # noqa: F401
    except ImportError:
        return False, "Python package 'pytesseract' is not installed."

    exe = find_tesseract_executable()
    if not exe:
        return (
            False,
            "Tesseract OCR binary was not found on this machine. "
            "Text-based PDFs still work via PyMuPDF, while scanned PDFs and images "
            "require Tesseract OCR (installed via packages.txt on Streamlit Community Cloud "
            "or manually on Windows/macOS/Linux).",
        )
    return True, exe


def validate_uploaded_file(filename: str, file_bytes: bytes) -> Optional[str]:
    """Validate extension, emptiness, and size before processing.

    Returns an error message string if invalid, or ``None`` if valid.
    """
    if not filename:
        return "No file name was provided."

    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        allowed_list = ", ".join(sorted(e.lstrip(".").upper() for e in ALLOWED_EXTENSIONS))
        return f"Unsupported file type '{ext or 'unknown'}'. Please upload: {allowed_list}."

    if not file_bytes:
        return "The uploaded file is empty (0 bytes)."

    if len(file_bytes) > MAX_FILE_SIZE_BYTES:
        size_mb = len(file_bytes) / (1024 * 1024)
        limit_mb = MAX_FILE_SIZE_BYTES / (1024 * 1024)
        return f"File is too large ({size_mb:.2f} MB). Maximum allowed size is {limit_mb:.0f} MB."

    # Validate actual file content signatures (magic bytes) so renamed or
    # corrupted files fail with an understandable message before parsing.
    header = file_bytes[:1024]
    if ext == ".pdf" and b"%PDF-" not in header:
        return (
            "This file is named as a PDF, but its contents do not look like a valid PDF document "
            "(it may be corrupted or renamed)."
        )
    if ext == ".png" and not file_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return (
            "This file is named as a PNG image, but its contents are not a valid PNG "
            "(it may be corrupted or renamed)."
        )
    if ext in {".jpg", ".jpeg"} and not file_bytes.startswith(b"\xff\xd8\xff"):
        return (
            "This file is named as a JPEG image, but its contents are not a valid JPEG "
            "(it may be corrupted or renamed)."
        )

    return None


def _run_tesseract_on_image(image: Image.Image) -> tuple[str, Optional[float], int, list[str]]:
    """Run Tesseract OCR on a Pillow image and compute mean word confidence.

    OCR confidence reflects Tesseract's average word-level recognition score
    (0-100). It does NOT guarantee field-level or financial accuracy.
    """
    import pytesseract

    exe = find_tesseract_executable()
    if not exe:
        raise RuntimeError("Tesseract OCR binary is not installed or not on PATH.")
    pytesseract.pytesseract.tesseract_cmd = exe

    warnings: list[str] = []

    # Gentle preprocessing: convert to grayscale and improve contrast
    prepared = ImageOps.grayscale(image)
    # Apply EXIF orientation if present
    prepared = ImageOps.exif_transpose(prepared)

    text = pytesseract.image_to_string(prepared, config="--oem 3 --psm 6")

    mean_conf: Optional[float] = None
    word_count = 0
    try:
        data = pytesseract.image_to_data(
            prepared,
            config="--oem 3 --psm 6",
            output_type=pytesseract.Output.DICT,
        )
        confidences: list[float] = []
        for word, conf in zip(data.get("text", []), data.get("conf", [])):
            if not str(word).strip():
                continue
            try:
                conf_val = float(conf)
            except (TypeError, ValueError):
                continue
            if conf_val >= 0:
                confidences.append(conf_val)
                word_count += 1
        if confidences:
            mean_conf = round(sum(confidences) / len(confidences), 1)
    except Exception as exc:
        warnings.append(f"Could not compute OCR word-level confidence: {exc}")

    return text.strip(), mean_conf, word_count, warnings


def _extract_from_pdf(file_bytes: bytes) -> ExtractionResult:
    """Extract text from a PDF using PyMuPDF, falling back to OCR if sparse."""
    try:
        import pymupdf
    except ImportError:
        return ExtractionResult(
            success=False,
            error="PyMuPDF is not installed. Run: pip install PyMuPDF",
        )

    warnings: list[str] = []
    try:
        doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    except Exception as exc:
        return ExtractionResult(
            success=False,
            error=f"Could not open PDF file. It may be corrupted or not a valid PDF. ({exc})",
        )

    with doc:
        if doc.is_encrypted:
            return ExtractionResult(
                success=False,
                page_count=doc.page_count,
                error="This PDF is password-protected/encrypted. Please upload an unlocked copy.",
            )

        page_count = doc.page_count
        if page_count == 0:
            return ExtractionResult(
                success=False,
                page_count=0,
                error="This PDF contains zero pages.",
            )

        if page_count > MAX_PDF_PAGES:
            return ExtractionResult(
                success=False,
                page_count=page_count,
                error=(
                    f"This PDF has {page_count} pages, exceeding the prototype limit of "
                    f"{MAX_PDF_PAGES} pages per single invoice."
                ),
            )

        # Step 1: Attempt embedded text extraction with PyMuPDF
        page_texts: list[str] = []
        for page in doc:
            page_text = page.get_text("text") or ""
            page_texts.append(page_text.strip())

        combined_text = "\n\n".join(t for t in page_texts if t).strip()
        non_ws_chars = len("".join(combined_text.split()))

        if non_ws_chars >= MIN_EMBEDDED_TEXT_CHARS:
            return ExtractionResult(
                success=True,
                raw_text=combined_text,
                method=METHOD_PDF_TEXT,
                method_label="Embedded PDF Text (PyMuPDF)",
                page_count=page_count,
                char_count=len(combined_text),
                used_ocr_fallback=False,
                ocr_available=check_tesseract_available()[0],
                warnings=warnings,
            )

        # Step 2: Fallback to Tesseract OCR for scanned / sparse-text PDFs
        ocr_ok, ocr_info = check_tesseract_available()
        if not ocr_ok:
            if non_ws_chars > 0:
                warnings.append(
                    f"Embedded PDF text is very short ({non_ws_chars} non-whitespace characters) "
                    "and Tesseract OCR is not available for fallback."
                )
                return ExtractionResult(
                    success=True,
                    raw_text=combined_text,
                    method=METHOD_PDF_TEXT,
                    method_label="Embedded PDF Text (PyMuPDF — sparse, OCR unavailable)",
                    page_count=page_count,
                    char_count=len(combined_text),
                    used_ocr_fallback=False,
                    ocr_available=False,
                    warnings=warnings,
                )
            return ExtractionResult(
                success=False,
                method=METHOD_NONE,
                method_label="OCR Fallback Unavailable",
                page_count=page_count,
                char_count=0,
                used_ocr_fallback=True,
                ocr_available=False,
                error=(
                    "This PDF appears to be scanned or image-only (little or no embedded text), "
                    f"and OCR fallback could not run: {ocr_info}"
                ),
            )

        warnings.append(
            f"PDF contained only {non_ws_chars} non-whitespace characters of embedded text "
            f"(below threshold {MIN_EMBEDDED_TEXT_CHARS}); fell back to Tesseract OCR."
        )

        ocr_pages: list[str] = []
        conf_values: list[float] = []
        total_words = 0

        for idx, page in enumerate(doc, start=1):
            try:
                pix = page.get_pixmap(dpi=OCR_RENDER_DPI, alpha=False)
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                page_ocr_text, mean_conf, word_count, page_warnings = _run_tesseract_on_image(img)
                warnings.extend(f"Page {idx}: {w}" for w in page_warnings)
                if page_ocr_text:
                    ocr_pages.append(page_ocr_text)
                if mean_conf is not None and word_count > 0:
                    conf_values.extend([mean_conf] * word_count)
                    total_words += word_count
            except Exception as exc:
                warnings.append(f"Page {idx}: OCR failed ({exc}).")

        ocr_combined = "\n\n".join(ocr_pages).strip()
        if not ocr_combined:
            return ExtractionResult(
                success=False,
                method=METHOD_OCR_PDF,
                method_label="Tesseract OCR (Scanned PDF Fallback)",
                page_count=page_count,
                char_count=0,
                used_ocr_fallback=True,
                ocr_available=True,
                warnings=warnings,
                error=(
                    "No readable text could be extracted from this PDF via embedded text or OCR. "
                    "The document may be blank, very blurry, or unreadable."
                ),
            )

        overall_conf = round(sum(conf_values) / len(conf_values), 1) if conf_values else None
        if overall_conf is not None and overall_conf < 70:
            warnings.append(
                f"Low average OCR word confidence ({overall_conf}%). "
                "Please inspect the raw extracted text carefully before relying on any field."
            )

        return ExtractionResult(
            success=True,
            raw_text=ocr_combined,
            method=METHOD_OCR_PDF,
            method_label="Tesseract OCR (Scanned PDF Fallback)",
            page_count=page_count,
            char_count=len(ocr_combined),
            used_ocr_fallback=True,
            ocr_available=True,
            ocr_mean_confidence=overall_conf,
            ocr_word_count=total_words,
            warnings=warnings,
        )


def _extract_from_image(file_bytes: bytes) -> ExtractionResult:
    """Extract text from an uploaded PNG/JPG/JPEG image using Tesseract OCR."""
    try:
        with Image.open(io.BytesIO(file_bytes)) as img:
            img.load()
            width, height = img.size
            if width < 20 or height < 20:
                return ExtractionResult(
                    success=False,
                    error=f"Image dimensions ({width}x{height}) are too small to contain a readable invoice.",
                )
            image_copy = img.copy()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        return ExtractionResult(
            success=False,
            error=f"Could not open image file. It may be corrupted or unreadable. ({exc})",
        )

    ocr_ok, ocr_info = check_tesseract_available()
    if not ocr_ok:
        return ExtractionResult(
            success=False,
            method=METHOD_NONE,
            method_label="Tesseract OCR Unavailable",
            page_count=1,
            ocr_available=False,
            error=f"Cannot read uploaded image without Tesseract OCR: {ocr_info}",
        )

    try:
        text, mean_conf, word_count, warnings = _run_tesseract_on_image(image_copy)
    except Exception as exc:
        return ExtractionResult(
            success=False,
            method=METHOD_OCR_IMAGE,
            method_label="Tesseract OCR (Image)",
            page_count=1,
            ocr_available=True,
            error=f"Tesseract OCR failed on this image: {exc}",
        )

    if not text:
        return ExtractionResult(
            success=False,
            method=METHOD_OCR_IMAGE,
            method_label="Tesseract OCR (Image)",
            page_count=1,
            char_count=0,
            ocr_available=True,
            warnings=warnings,
            error="No readable text was detected in the uploaded image. It may be blank or too blurry.",
        )

    if mean_conf is not None and mean_conf < 70:
        warnings.append(
            f"Low average OCR word confidence ({mean_conf}%). "
            "Verify every extracted value against the original document."
        )

    return ExtractionResult(
        success=True,
        raw_text=text,
        method=METHOD_OCR_IMAGE,
        method_label="Tesseract OCR (Image)",
        page_count=1,
        char_count=len(text),
        used_ocr_fallback=False,
        ocr_available=True,
        ocr_mean_confidence=mean_conf,
        ocr_word_count=word_count,
        warnings=warnings,
    )


def extract_text_from_document(filename: str, file_bytes: bytes) -> ExtractionResult:
    """Validate an uploaded invoice file and extract text using PyMuPDF or OCR."""
    validation_error = validate_uploaded_file(filename, file_bytes)
    if validation_error:
        return ExtractionResult(success=False, error=validation_error)

    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        return _extract_from_pdf(file_bytes)
    return _extract_from_image(file_bytes)


def render_document_preview(filename: str, file_bytes: bytes, page_index: int = 0) -> Optional[bytes]:
    """Render a PNG preview of the first page of a PDF or validate an image upload.

    Returns PNG/image bytes on success, or ``None`` if the document cannot be previewed.
    Never raises on corrupted/unsupported files.
    """
    if validate_uploaded_file(filename, file_bytes) is not None:
        return None

    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        try:
            import pymupdf

            with pymupdf.open(stream=file_bytes, filetype="pdf") as doc:
                if doc.is_encrypted or doc.page_count == 0:
                    return None
                idx = max(0, min(page_index, doc.page_count - 1))
                pix = doc[idx].get_pixmap(dpi=130, alpha=False)
                return pix.tobytes("png")
        except Exception:
            return None

    try:
        with Image.open(io.BytesIO(file_bytes)) as img:
            img.load()
            buf = io.BytesIO()
            ImageOps.exif_transpose(img).convert("RGB").save(buf, format="PNG")
            return buf.getvalue()
    except Exception:
        return None
