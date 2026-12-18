from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Optional, Union

MONEY_Q = Decimal("0.01")
QTY_Q = Decimal("0.001")
ZERO_MONEY = Decimal("0.00")
ZERO_QTY = Decimal("0.000")
HUNDRED = Decimal("100")

NumericInput = Optional[Union[Decimal, int, float, str]]


def to_decimal(value: NumericInput, default: Decimal = Decimal("0")) -> Decimal:
    """Convert numeric inputs to Decimal without binary float rounding drift."""
    if value is None:
        return default
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return default


def money(value: NumericInput, default: Decimal = ZERO_MONEY) -> Decimal:
    """Quantize a monetary value to 2 decimal places using ROUND_HALF_UP."""
    return to_decimal(value, default=default).quantize(MONEY_Q, rounding=ROUND_HALF_UP)


def qty(value: NumericInput, default: Decimal = ZERO_QTY) -> Decimal:
    """Quantize a quantity value to 3 decimal places using ROUND_HALF_UP."""
    return to_decimal(value, default=default).quantize(QTY_Q, rounding=ROUND_HALF_UP)


def as_float(value: NumericInput, digits: int = 2) -> float:
    """Serialize a Decimal or numeric value cleanly to float at a deterministic scale."""
    d = to_decimal(value, default=Decimal("0"))
    if digits <= 0:
        return float(int(d.quantize(Decimal("1"), rounding=ROUND_HALF_UP)))
    q = Decimal("1." + ("0" * digits))
    return float(d.quantize(q, rounding=ROUND_HALF_UP))


def json_default(obj: Any) -> Any:
    """JSON fallback encoder converting Decimal values cleanly for logs/events."""
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")
