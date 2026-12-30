"""Finds the amounts in a text. So code can check that the AI did not invent one."""

import re

NUMBER_WORDS = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen"
    " fifteen sixteen seventeen eighteen nineteen twenty"
).split()
AS_DIGITS = {word: str(number) for number, word in enumerate(NUMBER_WORDS)}
# Amounts that SQL never gives us, so in most texts they are made up.
AMOUNT_WORDS = {
    *("thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"),
    *("dozen", "dozens", "hundred", "hundreds", "thousand", "percent", "majority"),
    *("half", "third", "quarter", "twice", "double", "doubled", "triple", "tripled"),
}


def numbers_in(text: str) -> set[str]:
    """All amounts, as digits where possible: "Six of 20, that is 30 %" gives 6, 20 and 30%."""
    found = set()
    for digits, percent, word in re.findall(
        r"(\d+(?:[.,:/]\d+)*)(\s*%)?|([a-z]+)", text.lower().replace("per cent", "percent")
    ):
        if digits:
            found.add(digits + percent.strip())
        elif word in AS_DIGITS:
            found.add(AS_DIGITS[word])
        elif word in AMOUNT_WORDS:
            found.add(word)
    return found
