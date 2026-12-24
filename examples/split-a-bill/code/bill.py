"""Splitting a bill, with its tip, in whole cents."""

import math
import re
import sys
from decimal import Decimal
from fractions import Fraction

from money import format_cents

EXIT_BAD_INPUT = 2

# [0-9] rather than \d, which also matches the digits of other scripts.
TOTAL_FORM = r"-?[0-9]+(\.[0-9]{1,2})?"
PEOPLE_FORM = r"-?[0-9]+"
TIP_FORM = r"-?[0-9]+(\.[0-9]+)?"


def split_bill(total_cents: int, people: int, tip_percent: Decimal) -> list[int]:
    """Returns each person's share in cents, in person order."""
    _check_total(total_cents)
    _check_people(people)
    _check_tip(tip_percent)

    # Fraction, because Decimal would round a long tip to 28 digits.
    exact_tip = total_cents * Fraction(tip_percent) / 100
    tip_cents = math.floor(exact_tip + Fraction(1, 2))  # half a cent rounds up
    share, leftover = divmod(total_cents + tip_cents, people)
    # The first people pay the leftover cents (decided).
    return [share + 1] * leftover + [share] * (people - leftover)


def main(arguments: list[str]) -> int:
    """Prints the shares and their total, or what is wrong, and returns the exit code."""
    try:
        shares = split_bill(*_read_arguments(arguments))
    except ValueError as error:
        print(error, file=sys.stderr)
        return EXIT_BAD_INPUT
    for person, share in enumerate(shares, start=1):
        print(f"Person {person}: {format_cents(share)}")
    print(f"Total: {format_cents(sum(shares))}")
    return 0


def _read_arguments(arguments: list[str]) -> tuple[int, int, Decimal]:
    """Returns the total in cents, the people, and the tip in percent."""
    if len(arguments) != 3:
        raise ValueError("Usage: python bill.py <total> <people> <tip>")
    total, people, tip_percent = arguments
    # Each value is checked in full before the next one is read.
    return _read_total(total), _read_people(people), _read_tip(tip_percent)


def _read_total(text: str) -> int:
    """Returns a total written in dollars as cents."""
    if not re.fullmatch(TOTAL_FORM, text):
        raise ValueError("Total must be a number with at most two decimals, like 100.00.")
    # Fraction, because float would turn 1.15 dollars into 114 cents.
    total_cents = int(Fraction(text) * 100)
    _check_total(total_cents)
    return total_cents


def _read_people(text: str) -> int:
    if not re.fullmatch(PEOPLE_FORM, text):
        raise ValueError("People must be a whole number, like 3.")
    people = int(text)
    _check_people(people)
    return people


def _read_tip(text: str) -> Decimal:
    if not re.fullmatch(TIP_FORM, text):
        raise ValueError("Tip must be a number, like 12.5.")
    tip_percent = Decimal(text)
    _check_tip(tip_percent)
    return tip_percent


def _check_total(total_cents: int) -> None:
    if total_cents < 0:
        raise ValueError("Total must not be negative.")


def _check_people(people: int) -> None:
    if people < 1:
        raise ValueError("People must be at least 1.")


def _check_tip(tip_percent: Decimal) -> None:
    if tip_percent < 0:
        raise ValueError("Tip must not be negative.")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
