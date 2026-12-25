# Bill splitting

Last modified: 2026-12-24

## Summary
Bill splitting takes a total, a number of people, and a tip in percent, and works out each person's share in whole cents, tip included. The shares add up to the total with its tip, to the cent. The function `split_bill` returns the shares, and the command `python bill.py <total> <people> <tip>` prints them, followed by the total with its tip.

## Behavior
- `split_bill(total_cents: int, people: int, tip_percent: Decimal)` returns a list of shares in cents, in person order: the first item is person 1.
- The tip is `tip_percent` percent of the total, rounded to a whole cent before it is added to the total. Exactly half a cent rounds up.
- The tip is calculated exactly, however many digits the percent has.
- Each share is the total with its tip divided by the people, rounded down.
- The leftover cents go to the first people, one cent each ([decision](decision.md)).
- A total of 0 and a tip of 0 are valid.
- More people than cents is valid: those left without a cent have a share of 0.
- A total below 0 raises `ValueError` with `Total must not be negative.`
- People below 1 raise `ValueError` with `People must be at least 1.`
- A tip below 0 raises `ValueError` with `Tip must not be negative.`
- The values are checked in the order total, people, tip, and only the first bad one is reported.
- The command takes the total in dollars, with no decimals or up to two, such as `100`, `100.5`, or `100.00`. It turns the total into cents exactly.
- The command's tip is a percent that may have decimals, such as `12.5`.
- The command prints one line per person to standard output, in person order and numbered from 1, such as `Person 1: $36.67`, and exits with code 0.
- After the people, the command prints one last line with the total including the tip, such as `Total: $110.00`. Its amount is the sum of the shares.
- The command reads a number as the digits 0 to 9, optionally followed by a decimal point and more digits, with an optional minus sign in front. A dollar sign, a comma, a plus sign, a space, an exponent, `nan`, `inf`, `.5`, `5.`, and empty text are not numbers.
- A bad call to the command prints one line to standard error, nothing to standard output, and exits with code `EXIT_BAD_INPUT`.
- The command checks the number of arguments first. Then it checks the form and the range of the total, of the people, and of the tip, in that order, and reports only the first problem.
- Not exactly three arguments: `Usage: python bill.py <total> <people> <tip>`
- A total that is not a number, or has more than two decimals: `Total must be a number with at most two decimals, like 100.00.`
- People that are not a whole number, which includes any decimal point: `People must be a whole number, like 3.`
- A tip that is not a number: `Tip must be a number, like 12.5.`
- A value out of range prints the same message as `split_bill` raises for it.

## Constants
- `EXIT_BAD_INPUT` = 2 (exit code), in `bill.py`.

## Files
- `bill.py`: holds `split_bill` and the command.
- `money.py`: writes an amount in cents as dollars, such as `$12.05`.

## Dependencies
None.

## Limitations and placeholders
None.

## Stubs and fakes
None.

## Tests
- `tests/test_bill.py`
- `tests/test_money.py`
