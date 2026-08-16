"""Money parsing. Everything is a float in dollars so Part C can just do arithmetic on
it without unwrapping strings first."""

import re


def parse_money(text):
    if not text:
        return None
    match = re.search(r"[\d,]+(?:\.\d+)?", text)
    if not match:
        return None
    return float(match.group(0).replace(",", ""))
