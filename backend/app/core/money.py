"""Monetary values.

Storage policy (decided in Task 2, do not change without a data migration):

* Amounts are stored as **integer minor units** (``BigInteger``) next to a ``currency``
  column holding the ISO 4217 code (``CHAR(3)``/``String(3)``).
* The number of decimal places ("exponent") is per currency: JPY = 0, INR/USD = 2,
  KWD = 3, ...  ``to_minor_units`` / ``from_minor_units`` are the only conversions.
* Floating point is forbidden everywhere. ``float`` inputs raise ``TypeError``.
* Conversion never rounds silently: more precision than the currency allows raises
  ``MoneyPrecisionError`` unless the caller passes an explicit ``rounding`` mode.
"""

from __future__ import annotations

import functools
from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Final

# Exponent (number of minor-unit digits) per supported ISO 4217 currency.
# Extend deliberately: every currency we accept must have a known exponent.
CURRENCY_EXPONENTS: Final[dict[str, int]] = {
    # 0 decimals
    "JPY": 0,
    "KRW": 0,
    "VND": 0,
    "CLP": 0,
    # 2 decimals
    "INR": 2,
    "USD": 2,
    "EUR": 2,
    "GBP": 2,
    "AED": 2,
    "AUD": 2,
    "BRL": 2,
    "CAD": 2,
    "CHF": 2,
    "CNY": 2,
    "DKK": 2,
    "HKD": 2,
    "IDR": 2,
    "MXN": 2,
    "MYR": 2,
    "NOK": 2,
    "NZD": 2,
    "PHP": 2,
    "SAR": 2,
    "SEK": 2,
    "SGD": 2,
    "THB": 2,
    "ZAR": 2,
    # 3 decimals
    "BHD": 3,
    "JOD": 3,
    "KWD": 3,
    "OMR": 3,
}

# Largest value that fits a signed 64-bit BigInteger column.
MAX_MINOR_UNITS: Final[int] = 2**63 - 1
MIN_MINOR_UNITS: Final[int] = -(2**63)

# Enough precision that scaling by a power of ten is always exact for in-range values.
_PRECISION: Final[int] = 60


class UnsupportedCurrencyError(ValueError):
    """The currency code is not in ``CURRENCY_EXPONENTS``."""


class MoneyPrecisionError(ValueError):
    """The amount has more decimal places than the currency allows."""


class CurrencyMismatchError(ValueError):
    """Arithmetic or comparison between two different currencies."""


def normalize_currency(currency: str) -> str:
    """Return the upper-case ISO 4217 code, or raise if unsupported."""
    if not isinstance(currency, str):
        raise TypeError(f"currency must be str, got {type(currency).__name__}")
    code = currency.strip().upper()
    if code not in CURRENCY_EXPONENTS:
        raise UnsupportedCurrencyError(f"unsupported currency: {currency!r}")
    return code


def currency_exponent(currency: str) -> int:
    return CURRENCY_EXPONENTS[normalize_currency(currency)]


def _check_int(value: object, name: str) -> int:
    # bool is a subclass of int; True/False are never valid amounts.
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be int, got {type(value).__name__}")
    return value


def _check_range(minor: int) -> int:
    if not MIN_MINOR_UNITS <= minor <= MAX_MINOR_UNITS:
        raise ValueError("amount is outside the supported range")
    return minor


def to_minor_units(amount: Decimal | int, currency: str, *, rounding: str | None = None) -> int:
    """Convert a major-unit amount (``Decimal``/``int``) to integer minor units.

    ``rounding`` is one of the ``decimal.ROUND_*`` constants. When omitted, an amount with
    more fractional digits than the currency supports raises ``MoneyPrecisionError``.
    """
    if isinstance(amount, float):
        raise TypeError("float amounts are forbidden; use Decimal or int")
    if isinstance(amount, bool) or not isinstance(amount, Decimal | int):
        raise TypeError(f"amount must be Decimal or int, got {type(amount).__name__}")

    exponent = currency_exponent(currency)
    dec = Decimal(amount)
    if not dec.is_finite():
        raise ValueError("amount must be finite")

    with localcontext() as ctx:
        ctx.prec = _PRECISION
        scaled = dec.scaleb(exponent)
        if rounding is None:
            if scaled != scaled.to_integral_value():
                raise MoneyPrecisionError(
                    f"{amount} has more than {exponent} decimal places for {currency.upper()}"
                )
            return _check_range(int(scaled))
        return _check_range(int(scaled.quantize(Decimal(1), rounding=rounding)))


def from_minor_units(minor_units: int, currency: str) -> Decimal:
    """Convert integer minor units to an exact ``Decimal`` in major units."""
    _check_int(minor_units, "minor_units")
    exponent = currency_exponent(currency)
    with localcontext() as ctx:
        ctx.prec = _PRECISION
        return Decimal(minor_units).scaleb(-exponent)


@functools.total_ordering
@dataclass(frozen=True, slots=True)
class Money:
    """Immutable amount in integer minor units with its currency."""

    minor_units: int
    currency: str

    def __post_init__(self) -> None:
        _check_range(_check_int(self.minor_units, "minor_units"))
        object.__setattr__(self, "currency", normalize_currency(self.currency))

    @classmethod
    def from_decimal(
        cls, amount: Decimal | int, currency: str, *, rounding: str | None = None
    ) -> Money:
        return cls(to_minor_units(amount, currency, rounding=rounding), currency)

    @classmethod
    def zero(cls, currency: str) -> Money:
        return cls(0, currency)

    @property
    def amount(self) -> Decimal:
        return from_minor_units(self.minor_units, self.currency)

    @property
    def is_negative(self) -> bool:
        return self.minor_units < 0

    def _require_same_currency(self, other: Money) -> None:
        if self.currency != other.currency:
            raise CurrencyMismatchError(f"{self.currency} vs {other.currency}")

    def __add__(self, other: object) -> Money:
        if not isinstance(other, Money):
            return NotImplemented
        self._require_same_currency(other)
        return Money(self.minor_units + other.minor_units, self.currency)

    def __sub__(self, other: object) -> Money:
        if not isinstance(other, Money):
            return NotImplemented
        self._require_same_currency(other)
        return Money(self.minor_units - other.minor_units, self.currency)

    def __neg__(self) -> Money:
        return Money(-self.minor_units, self.currency)

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, Money):
            return NotImplemented
        self._require_same_currency(other)
        return self.minor_units < other.minor_units

    def __str__(self) -> str:
        return f"{self.amount} {self.currency}"
