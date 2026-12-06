"""Indian phone number normalization and validation helpers."""
import re


def normalize_indian_mobile(raw_value) -> tuple[str, bool, str]:
    """
    Normalize a raw mobile string/int into canonical Indian 10-digit and WhatsApp E.164 digits.

    Returns (normalized_10_or_raw, is_valid_indian_mobile, whatsapp_digits_with_91).
    """
    if raw_value is None:
        return "", False, ""
    raw_str = str(raw_value).strip()
    if not raw_str:
        return "", False, ""

    digits = re.sub(r"\D", "", raw_str)
    # Handle +91XXXXXXXXXX or 91XXXXXXXXXX or 0XXXXXXXXXX
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]

    if len(digits) == 10 and digits[0] in ("6", "7", "8", "9"):
        return digits, True, f"91{digits}"
    return raw_str, False, ""


def format_whatsapp_number(mobile: str) -> str:
    """Return digits formatted for https://wa.me/<digits> (91XXXXXXXXXX)."""
    norm, is_valid, wa_digits = normalize_indian_mobile(mobile)
    if is_valid:
        return wa_digits
    digits = re.sub(r"\D", "", mobile or "")
    if len(digits) == 10:
        return f"91{digits}"
    return digits
