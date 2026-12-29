from app.config import ROUNDING_TOLERANCE
from app.schema import Receipt


def check_receipt(receipt: Receipt, tolerance: float = ROUNDING_TOLERANCE) -> dict:
    """Run deterministic math and sanity checks on an extracted Receipt.

    Supports both tax-exclusive (subtotal + tax ≈ total) and tax-inclusive
    (subtotal ≈ total, tax printed as a breakdown already inside total) receipts.

    Returns a dictionary with:
      - status: "PASS", "WARN", or "FAIL"
      - issues: list of human-readable messages explaining what happened
    """
    issues: list[str] = []
    status = "PASS"

    # 1. Basic sanity checks
    if not receipt.company.strip():
        issues.append("FAIL: company name is empty")
        status = "FAIL"

    if receipt.total <= 0:
        issues.append(f"FAIL: total must be positive, got {receipt.total}")
        status = "FAIL"

    tax = receipt.tax or 0.0

    # 2. Check subtotal & tax vs. total (when subtotal is present)
    if receipt.subtotal is not None:
        exclusive_expected = round(receipt.subtotal + tax, 2)
        exclusive_diff = round(abs(exclusive_expected - receipt.total), 2)
        inclusive_diff = round(abs(receipt.subtotal - receipt.total), 2)

        # Tax-inclusive: subtotal already equals total while a valid tax breakdown sits inside it
        is_inclusive = tax > 0 and tax < receipt.total and inclusive_diff <= tolerance

        if exclusive_diff == 0:
            pass  # Exact tax-exclusive match
        elif exclusive_diff <= tolerance:
            issues.append(
                f"WARN: small rounding gap of {exclusive_diff} "
                f"(subtotal {receipt.subtotal} + tax {tax} = {exclusive_expected} vs total {receipt.total})"
            )
            if status == "PASS":
                status = "WARN"
        elif is_inclusive:
            if inclusive_diff > 0:
                issues.append(
                    f"WARN: tax-inclusive receipt with rounding gap of {inclusive_diff} "
                    f"(subtotal {receipt.subtotal} ≈ total {receipt.total}, incl. tax {tax})"
                )
            else:
                issues.append(
                    f"WARN: tax-inclusive match detected "
                    f"(subtotal {receipt.subtotal} == total {receipt.total}, incl. tax {tax})"
                )
            if status == "PASS":
                status = "WARN"
        else:
            issues.append(
                f"FAIL: subtotal ({receipt.subtotal}) + tax ({tax}) = {exclusive_expected}, "
                f"but total is {receipt.total} (diff {exclusive_diff})"
            )
            status = "FAIL"

    # 3. Check sum(line_items) vs. subtotal (pre-tax) OR total (tax-inclusive items)
    if receipt.line_items:
        items_sum = round(sum(item.price for item in receipt.line_items), 2)
        sub_diff = (
            round(abs(items_sum - receipt.subtotal), 2)
            if receipt.subtotal is not None
            else None
        )
        total_diff = round(abs(items_sum - receipt.total), 2)

        # Pick the closest valid target (pre-tax subtotal OR tax-inclusive total)
        if sub_diff is not None and sub_diff <= total_diff:
            best_target, best_diff, label = receipt.subtotal, sub_diff, "subtotal"
        else:
            best_target, best_diff, label = receipt.total, total_diff, "total"

        if best_diff > tolerance:
            issues.append(
                f"FAIL: line items sum to {items_sum}, but expected {label} {best_target} (diff {best_diff})"
            )
            status = "FAIL"
        elif best_diff > 0:
            issues.append(
                f"WARN: line items sum to {items_sum} vs {label} {best_target} (small gap {best_diff})"
            )
            if status == "PASS":
                status = "WARN"

    return {"status": status, "issues": issues}
