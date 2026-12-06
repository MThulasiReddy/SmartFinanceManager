"""Shared Decimal precision and rounding helpers for all financial calculations."""
from decimal import Decimal, InvalidOperation, ROUND_DOWN, ROUND_HALF_UP, ROUND_UP

ZERO = Decimal("0.00")
TWO_PLACES = Decimal("0.01")
FOUR_PLACES = Decimal("0.0001")
HUNDRED = Decimal("100")

ROUNDING_MODE_MAP = {
    "ROUND_HALF_UP": ROUND_HALF_UP,
    "ROUND_DOWN": ROUND_DOWN,
    "ROUND_UP": ROUND_UP,
    "NEAREST_RUPEE": ROUND_HALF_UP,
}


def to_decimal(value, default: Decimal | None = ZERO) -> Decimal | None:
    """Safely convert strings/ints/Decimals to Decimal; never uses float math."""
    if value is None or value == "":
        return default
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        return default
    if isinstance(value, float):
        # Convert float via str to avoid binary IEEE-754 representation artifacts
        value = str(value)
    try:
        cleaned = str(value).strip().replace(",", "").replace("₹", "")
        if not cleaned:
            return default
        return Decimal(cleaned)
    except (InvalidOperation, ValueError, TypeError):
        return default


def round_money(amount: Decimal, rounding_mode: str = "ROUND_HALF_UP") -> Decimal:
    """Round a monetary Decimal value according to loan-configured rounding rules."""
    val = to_decimal(amount, ZERO) or ZERO
    if rounding_mode == "NEAREST_RUPEE":
        return val.quantize(Decimal("1"), rounding=ROUND_HALF_UP).quantize(TWO_PLACES)
    py_mode = ROUNDING_MODE_MAP.get(rounding_mode, ROUND_HALF_UP)
    return val.quantize(TWO_PLACES, rounding=py_mode)


def format_inr(amount: Decimal | str | int | None) -> str:
    """Format a numeric amount in Indian rupee style (e.g. 1,50,000.00)."""
    val = round_money(to_decimal(amount, ZERO) or ZERO)
    sign = "-" if val < 0 else ""
    abs_val = abs(val)
    whole, frac = f"{abs_val:.2f}".split(".")
    if len(whole) <= 3:
        formatted = whole
    else:
        last_three = whole[-3:]
        rest = whole[:-3]
        groups = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        formatted = ",".join(groups + [last_three])
    return f"{sign}₹{formatted}.{frac}"
