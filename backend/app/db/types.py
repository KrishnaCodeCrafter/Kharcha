"""Column type aliases shared by every module, so money columns never diverge.

Money policy (see app/core/money.py): integer minor units + ISO 4217 currency code.

    amount_minor: Mapped[int] = mapped_column(MinorUnits)
    currency: Mapped[str] = mapped_column(CurrencyCode)
"""

from sqlalchemy import BigInteger, String

MinorUnits = BigInteger()
CurrencyCode = String(3)
