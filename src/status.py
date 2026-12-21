"""Status determination helpers for InvoiceGuard AI.

Important principle:
``CHECKS PASSED`` means automated rules did not detect an error or duplicate.
It does NOT mean payment is approved. All invoices still require human review.
"""

from __future__ import annotations

from src.models import (
    STATUS_CHECKS_PASSED,
    STATUS_MANUAL_REVIEW,
    STATUS_REVIEWED_BY_CLERK,
    ValidationIssue,
)


def determine_verification_status(
    issues: list[ValidationIssue],
    reviewed_by_clerk: bool = False,
) -> str:
    """Compute one of the three official verification statuses.

    Rules:
    - If a clerk explicitly marked the invoice as reviewed -> ``REVIEWED BY CLERK``.
    - If any issue has severity ``critical`` or ``warning`` (including failed
      checks, duplicates, missing critical fields, or unverified/incomplete
      extraction issues) -> ``MANUAL REVIEW REQUIRED``.
    - Otherwise -> ``CHECKS PASSED``.
    """
    if reviewed_by_clerk:
        return STATUS_REVIEWED_BY_CLERK

    for issue in issues:
        if issue.severity in {"critical", "warning"}:
            return STATUS_MANUAL_REVIEW

    return STATUS_CHECKS_PASSED
