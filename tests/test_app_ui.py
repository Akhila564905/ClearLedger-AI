"""Streamlit AppTest suite covering all core user journeys (Scenarios A-E)."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def _load_demo(label: str) -> AppTest:
    at = AppTest.from_file(APP_PATH, default_timeout=20)
    at.run()
    assert not at.exception, f"Initial render raised: {at.exception}"
    at.selectbox[0].select(label).run()
    load_btn = next(b for b in at.button if b.label == "Load Demo Invoice")
    load_btn.click().run()
    assert not at.exception, f"Loading '{label}' raised: {at.exception}"
    return at


def test_initial_screen_shows_clear_choices():
    at = AppTest.from_file(APP_PATH, default_timeout=20)
    at.run()
    assert not at.exception
    subheaders = [s.value for s in at.subheader]
    assert "Upload Invoice" in subheaders
    assert "Try Demo Invoice" in subheaders


def test_scenario_a_clean_invoice_and_human_review():
    at = _load_demo("1. Clean Invoice")
    assert not at.error
    # Check key extracted values
    inputs = {t.label: t.value for t in at.text_input}
    assert inputs["Vendor Name"] == "Alderbrook Grounds Care Ltd"
    assert inputs["Invoice Number"] == "AGC-2026-1001"
    assert inputs["Grand Total"] == "1008.00"
    # Confirm human review
    confirm_btn = next(b for b in at.button if b.label == "Confirm Human Review")
    confirm_btn.click().run()
    assert not at.exception
    assert any("Prototype review confirmation recorded" in s.value for s in at.success)


def test_scenario_b_duplicate_invoice_warning():
    at = _load_demo("2. Possible Duplicate")
    assert any("Possible Duplicate" in e.value for e in at.error)
    assert any("sample register" in e.value.lower() for e in at.error)


def test_scenario_c_incorrect_total_mismatch():
    at = _load_demo("3. Incorrect Total")
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Line Item Math"] == "Mismatch"
    assert metrics["Subtotal Math"] == "Mismatch"
    assert metrics["Grand Total Math"] == "Mismatch"


def test_scenario_d_missing_invoice_number_edit_and_rerun():
    at = _load_demo("4. Missing Invoice Number")
    inv_input = next(t for t in at.text_input if t.label == "Invoice Number")
    assert inv_input.value == ""
    # Clerk supplies the missing invoice number — should show unsaved warning first
    inv_input.set_value("WSD-2026-401").run()
    assert any("Unsaved changes" in w.value for w in at.warning)
    apply_btn = next(b for b in at.button if b.label == "Recheck Invoice")
    apply_btn.click().run()
    assert not at.exception
    updated_inv = next(t for t in at.text_input if t.label == "Invoice Number")
    assert updated_inv.value == "WSD-2026-401"
    assert any("clerk correction" in s.value for s in at.success)


def test_recheck_invalid_number_warning_persists():
    at = _load_demo("1. Clean Invoice")
    sub_input = next(t for t in at.text_input if t.label == "Subtotal")
    sub_input.set_value("not-a-number").run()
    recheck_btn = next(b for b in at.button if b.label == "Recheck Invoice")
    recheck_btn.click().run()
    assert not at.exception
    assert any("could not be read as a valid number" in w.value for w in at.warning)


def test_recheck_invalid_currency_flagged():
    at = _load_demo("1. Clean Invoice")
    cur_input = next(t for t in at.text_input if t.label == "Currency")
    cur_input.set_value("ZZZ").run()
    recheck_btn = next(b for b in at.button if b.label == "Recheck Invoice")
    recheck_btn.click().run()
    assert not at.exception
    assert any("Manual Review Required" in m.value for m in at.markdown)


def test_scenario_e_scanned_invoice_honest_ocr_handling():
    at = _load_demo("5. Scanned Invoice")
    assert not at.exception
    # Either OCR succeeded OR a clear honest error is shown (never silent blank)
    if at.error:
        assert any("tesseract" in e.value.lower() or "ocr" in e.value.lower() for e in at.error)
    else:
        inputs = {t.label: t.value for t in at.text_input}
        assert inputs["Vendor Name"] or inputs["Invoice Number"]


def test_clear_workspace_button_returns_to_landing():
    at = _load_demo("1. Clean Invoice")
    reset_btn = next(b for b in at.button if b.label == "Upload Different Invoice")
    reset_btn.click().run()
    assert not at.exception
    subheaders = [s.value for s in at.subheader]
    assert "Upload Invoice" in subheaders
    assert "Try Demo Invoice" in subheaders
