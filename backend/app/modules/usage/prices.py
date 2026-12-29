"""What each AI model costs. All prices live here. Last checked: 29 December 2026.

Prices are before tax. Check them again before you trust a big bill.
"""

from dataclasses import dataclass
from decimal import Decimal

RUPEES_PER_DOLLAR = Decimal("90")  # our own rough value, not a live exchange rate
MILLION = Decimal(1_000_000)
SECONDS_PER_MINUTE = Decimal(60)


@dataclass(frozen=True)
class Price:
    """A text model is paid by tokens, a speech model by minutes."""

    dollars_per_million_input: Decimal = Decimal(0)
    dollars_per_million_output: Decimal = Decimal(0)
    rupees_per_minute: Decimal = Decimal(0)

    def rupees(self, input_tokens: int, output_tokens: int, audio_seconds: float) -> Decimal:
        dollars = (
            input_tokens * self.dollars_per_million_input
            + output_tokens * self.dollars_per_million_output
        ) / MILLION
        minutes = Decimal(str(audio_seconds)) / SECONDS_PER_MINUTE
        return dollars * RUPEES_PER_DOLLAR + minutes * self.rupees_per_minute


PRICES = {
    "gemini-3.5-flash-lite": Price(
        dollars_per_million_input=Decimal("0.30"), dollars_per_million_output=Decimal("2.50")
    ),
    "gemini-embedding-2": Price(dollars_per_million_input=Decimal("0.20")),
    "saaras:v4": Price(rupees_per_minute=Decimal("0.49")),
}


def find_price(model: str) -> Price:
    if model not in PRICES:
        raise ValueError(f"No price for the model {model!r}. Add it to usage/prices.py first.")
    return PRICES[model]
