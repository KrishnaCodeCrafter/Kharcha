from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal

import pytest

from app.core.money import (
    CurrencyMismatchError,
    Money,
    MoneyPrecisionError,
    UnsupportedCurrencyError,
    currency_exponent,
    from_minor_units,
    to_minor_units,
)


@pytest.mark.parametrize(
    ("currency", "exponent"),
    [("JPY", 0), ("INR", 2), ("USD", 2), ("KWD", 3)],
)
def test_exponents(currency: str, exponent: int) -> None:
    assert currency_exponent(currency) == exponent


@pytest.mark.parametrize(
    ("amount", "currency", "minor"),
    [
        (Decimal("123.45"), "INR", 12345),
        (Decimal("123.45"), "USD", 12345),
        (Decimal("500"), "JPY", 500),
        (Decimal("1.234"), "KWD", 1234),
        (Decimal("-0.01"), "USD", -1),
        (Decimal("0"), "INR", 0),
        (10, "INR", 1000),
        (Decimal("0.1") + Decimal("0.2"), "USD", 30),
    ],
)
def test_round_trip(amount: Decimal | int, currency: str, minor: int) -> None:
    assert to_minor_units(amount, currency) == minor
    assert from_minor_units(minor, currency) == Decimal(amount)


def test_from_minor_units_keeps_exponent() -> None:
    assert str(from_minor_units(1000, "USD")) == "10.00"
    assert str(from_minor_units(500, "JPY")) == "500"
    assert str(from_minor_units(1, "KWD")) == "0.001"


def test_rejects_float() -> None:
    with pytest.raises(TypeError):
        to_minor_units(1.5, "USD")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        from_minor_units(1.5, "USD")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        Money(1.5, "USD")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        to_minor_units(True, "USD")


def test_rejects_str_amount() -> None:
    with pytest.raises(TypeError):
        to_minor_units("1.50", "USD")  # type: ignore[arg-type]


def test_no_silent_rounding() -> None:
    with pytest.raises(MoneyPrecisionError):
        to_minor_units(Decimal("1.005"), "USD")
    with pytest.raises(MoneyPrecisionError):
        to_minor_units(Decimal("0.5"), "JPY")


def test_explicit_rounding() -> None:
    assert to_minor_units(Decimal("1.005"), "USD", rounding=ROUND_HALF_UP) == 101
    assert to_minor_units(Decimal("1.005"), "USD", rounding=ROUND_HALF_EVEN) == 100


def test_rejects_non_finite_and_out_of_range() -> None:
    with pytest.raises(ValueError, match="finite"):
        to_minor_units(Decimal("NaN"), "USD")
    with pytest.raises(ValueError, match="range"):
        to_minor_units(Decimal("1E+30"), "USD")


def test_unsupported_currency() -> None:
    with pytest.raises(UnsupportedCurrencyError):
        currency_exponent("XXX")


def test_money_value_object() -> None:
    a = Money.from_decimal(Decimal("10.50"), "usd")
    assert a.currency == "USD"
    assert a.minor_units == 1050
    assert a.amount == Decimal("10.50")
    assert a + Money(50, "USD") == Money(1100, "USD")
    assert a - Money(1050, "USD") == Money.zero("USD")
    assert (-a).is_negative
    assert Money(1, "USD") < Money(2, "USD")
    assert str(a) == "10.50 USD"


def test_money_currency_mismatch() -> None:
    with pytest.raises(CurrencyMismatchError):
        Money(1, "USD") + Money(1, "INR")
    with pytest.raises(CurrencyMismatchError):
        Money(1, "USD") < Money(1, "INR")  # noqa: B015
