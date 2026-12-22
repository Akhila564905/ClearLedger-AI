"""Unit tests for file validation and document extraction."""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image

from src.extractor import (
    MAX_FILE_SIZE_BYTES,
    extract_text_from_document,
    render_document_preview,
    validate_uploaded_file,
)
from src.models import METHOD_PDF_TEXT

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "data" / "sample_invoices"


def test_unsupported_extension_rejected():
    res = extract_text_from_document("invoice.docx", b"fake content")
    assert not res.success
    assert "Unsupported file type" in res.error


def test_empty_file_rejected():
    res = extract_text_from_document("empty.pdf", b"")
    assert not res.success
    assert "empty" in res.error.lower()


def test_oversized_file_rejected():
    error = validate_uploaded_file("huge.pdf", b"a" * (MAX_FILE_SIZE_BYTES + 1))
    assert error is not None
    assert "too large" in error.lower()


def test_corrupted_pdf_handled_gracefully():
    res = extract_text_from_document("corrupt.pdf", b"not a real pdf header 12345")
    assert not res.success
    assert res.error


def test_corrupted_image_handled_gracefully():
    res = extract_text_from_document("broken.png", b"not a valid png")
    assert not res.success
    assert "corrupted" in res.error.lower() or "unreadable" in res.error.lower()


def test_tiny_image_rejected():
    buf = io.BytesIO()
    Image.new("RGB", (5, 5), color=(255, 255, 255)).save(buf, format="PNG")
    res = extract_text_from_document("tiny.png", buf.getvalue())
    assert not res.success
    assert "small" in res.error.lower()


def test_clean_pdf_uses_embedded_text_extraction():
    pdf_path = SAMPLES_DIR / "test1_clean_text.pdf"
    res = extract_text_from_document(pdf_path.name, pdf_path.read_bytes())
    assert res.success
    assert res.method == METHOD_PDF_TEXT
    assert res.used_ocr_fallback is False
    assert "Alderbrook Grounds Care Ltd" in res.raw_text
    assert res.page_count == 1
    assert res.char_count > 100


def test_scanned_pdf_never_silently_returns_empty():
    pdf_path = SAMPLES_DIR / "test5_scanned_invoice.pdf"
    res = extract_text_from_document(pdf_path.name, pdf_path.read_bytes())
    # Whether Tesseract is installed or not, the extractor must be honest:
    # either OCR succeeded with non-empty text OR it failed with a clear error.
    if res.success:
        assert res.used_ocr_fallback is True
        assert res.raw_text.strip() != ""
    else:
        assert res.used_ocr_fallback is True
        assert res.error.strip() != ""


def test_render_document_preview_returns_png_bytes():
    pdf_path = SAMPLES_DIR / "test1_clean_text.pdf"
    preview = render_document_preview(pdf_path.name, pdf_path.read_bytes())
    assert preview is not None
    assert preview[:8] == b"\x89PNG\r\n\x1a\n"
    # Corrupted file returns None gracefully
    assert render_document_preview("bad.pdf", b"not-a-pdf") is None


def test_render_document_preview_import_regression():
    """Regression test: ensure app.py can import render_document_preview from src.extractor."""
    import importlib
    import src.extractor as extractor_mod

    assert hasattr(extractor_mod, "render_document_preview")
    assert callable(extractor_mod.render_document_preview)
    assert "render_document_preview" in extractor_mod.__all__

    # Verify app module imports cleanly without ImportError
    app_mod = importlib.import_module("app")
    assert hasattr(app_mod, "main")


def test_render_document_preview_image_and_oversized():
    buf = io.BytesIO()
    Image.new("RGB", (120, 80), color=(240, 244, 248)).save(buf, format="PNG")
    preview = render_document_preview("scan.png", buf.getvalue())
    assert preview is not None
    assert preview[:8] == b"\x89PNG\r\n\x1a\n"
    # Oversized file returns None safely
    assert render_document_preview("big.pdf", b"%PDF-1.4" + b"0" * (MAX_FILE_SIZE_BYTES + 1)) is None


def test_disguised_file_content_rejected():
    res_pdf = extract_text_from_document("fake.pdf", b"plain text disguised as pdf")
    assert not res_pdf.success
    assert "corrupted" in res_pdf.error.lower() or "valid pdf" in res_pdf.error.lower()

    res_png = extract_text_from_document("fake.png", b"plain text disguised as png")
    assert not res_png.success
    assert "corrupted" in res_png.error.lower() or "valid png" in res_png.error.lower()

    res_jpg = extract_text_from_document("fake.jpg", b"plain text disguised as jpg")
    assert not res_jpg.success
    assert "corrupted" in res_jpg.error.lower() or "valid jpeg" in res_jpg.error.lower()


def test_encrypted_pdf_handled_gracefully():
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Secret invoice content")
    encrypted_bytes = doc.tobytes(
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        owner_pw="owner123",
        user_pw="user123",
    )
    doc.close()

    res = extract_text_from_document("locked.pdf", encrypted_bytes)
    assert not res.success
    assert "password" in res.error.lower() or "encrypted" in res.error.lower()
    assert render_document_preview("locked.pdf", encrypted_bytes) is None
