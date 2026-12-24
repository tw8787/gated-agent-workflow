# Spec: Feature 01: Split with a tip

Date: 2026-12-24
Purpose: The command and its function split a bill with its tip, so a group can see what each person pays, to the cent.

## Inputs

- Feature: [feature-01-split-with-a-tip](feature.md)
- Milestone: milestone-01-split-a-bill
- Conventions: the starter conventions
- Decisions in force: none yet. One pick below is marked as a decision.
- Done criteria: `python bill.py 100.00 3 10` prints three shares that add up to $110.00.

## Scope in

- A function `split_bill` that MUST return each person's share in whole cents, from a total in cents, a number of people, and a tip in percent.
- The shares MUST add up to the total with its tip, to the cent.
- A command, `python bill.py <total> <people> <tip>`, that MUST print one line per person, and then a last line with the total including the tip.
- Bad input MUST print one line saying what is wrong, and exit with code 2.

## Scope out

- Splitting by item.
- Other currencies.
- A line for the tip.
- Names for the people, or a choice of who pays the leftover cents.
- Upper limits on the total, the people, or the tip.
- Changes to `format_cents`.

## Design details

### Splitting the bill

A new file `bill.py` in the root of the repository holds the function:
`split_bill(total_cents: int, people: int, tip_percent: Decimal) -> list[int]`.

It works in this order:

1. It checks its values: total, then people, then tip. The first bad one raises `ValueError` with the message in the table.
2. The tip is `total_cents` times `tip_percent`, divided by 100. The result is rounded to a whole cent, and exactly half a cent rounds up.
3. The tip is added to the total.
4. Each person gets the sum divided by the people, rounded down. The leftover cents go to the first people, one cent each.

The list is in person order: the first item is person 1. No two shares differ by more than 1 cent.

The arithmetic MUST be exact. It MUST NOT use `float`, and it MUST NOT lose digits of a long tip to the default 28-digit precision of `Decimal`. `Fraction` from the standard library does both.

A total of 0 and a tip of 0 are valid. More people than cents is valid: those left without a cent have a share of 0.

| Value | Bad when | Message of the `ValueError` |
|---|---|---|
| `total_cents` | Below 0 | `Total must not be negative.` |
| `people` | Below 1 | `People must be at least 1.` |
| `tip_percent` | Below 0 | `Tip must not be negative.` |

New tests go in `tests/test_bill.py`. No existing test contradicts this section.

Acceptance criteria:

- Given a total of 10000, 3 people, and a tip of 10, when the bill is split, then the shares are 3667, 3667, 3666.
- Given a total of 1000, 4 people, and a tip of 0, when the bill is split, then the shares are 250, 250, 250, 250.
- Given a total of 100, 1 person, and a tip of 12.5, when the bill is split, then the share is 113, because 12.5 cents of tip round up to 13.
- Given a total of 49, 1 person, and a tip of 1, when the bill is split, then the share is 49, because 0.49 cents of tip round down to 0.
- Given a total of 100, 1 person, and a tip of 0.4999999999999999999999999999999, when the bill is split, then the share is 100.
- Given a total of 2, 3 people, and a tip of 0, when the bill is split, then the shares are 1, 1, 0.
- Given a total of 0, 2 people, and a tip of 10, when the bill is split, then the shares are 0, 0.
- Given a total of -1, when the bill is split, then it raises `ValueError` with `Total must not be negative.`
- Given 0 people, when the bill is split, then it raises `ValueError` with `People must be at least 1.`
- Given -1 people, when the bill is split, then it raises `ValueError` with `People must be at least 1.`
- Given a tip of -0.5, when the bill is split, then it raises `ValueError` with `Tip must not be negative.`

### The command

`bill.py` also holds `main(arguments: list[str]) -> int`. It takes the arguments without the name of the script, and returns the exit code. Running the file as a script passes the command line to `main` and exits with its result. Importing the file prints nothing.

A good call prints one line per person to standard output: `Person 1: $36.67`. People are numbered from 1. After them comes one last line with the total including the tip: `Total: $110.00`. It is printed for every good call, also for one person, a tip of 0, or a total of 0. Its amount is the sum of the shares, so the lines always add up to it, and `split_bill` does not change. Every amount is written by the existing `format_cents(cents: int) -> str` in `money.py`. The exit code is 0.

A bad call prints exactly one line to standard error, prints nothing to standard output, and returns `EXIT_BAD_INPUT`. It never shows a traceback.

The arguments are read as they are. A value that starts with a minus sign is a value, not an option, so `-5` reaches the check for negatives.

A number is written as one or more of the digits 0 to 9. A decimal point with one or more digits MAY follow. One minus sign MAY stand in front. Anything else is not a number: a dollar sign, a comma, a plus sign, a space, an exponent, `nan`, `inf`, `.5`, `5.`, or empty text.

- The total is in dollars, with at most two decimals. `100`, `100.5`, and `100.00` are valid. It is turned into cents without `float`.
- The people are a whole number, with no decimal point.
- The tip is in percent, with any number of decimals.

The number of arguments is checked first. Then each value is checked in full, its form and then its range, before the next one: total, people, tip. Only the first problem is reported.

| Problem | Line on standard error |
|---|---|
| Not exactly three arguments | `Usage: python bill.py <total> <people> <tip>` |
| The total is not a number, or has more than two decimals | `Total must be a number with at most two decimals, like 100.00.` |
| The total is below 0 | `Total must not be negative.` |
| The people are not a whole number | `People must be a whole number, like 3.` |
| The people are below 1 | `People must be at least 1.` |
| The tip is not a number | `Tip must be a number, like 12.5.` |
| The tip is below 0 | `Tip must not be negative.` |

The range messages are the same as those of `split_bill`. Each text MUST stand in the code once.

`tests/test_money.py` stays as it is. The last line changes what these tests in `tests/test_bill.py` expect on standard output:

| Existing test | New expectation |
|---|---|
| `test_script_prints_one_line_per_person` | Ends with the line `Total: $110.00` |
| `test_command_keeps_the_cents_of_a_total_exact` | Ends with the line `Total: $1.15` |
| `test_command_accepts_a_total_without_decimals` | Ends with the line `Total: $100.00` |
| `test_command_accepts_a_total_with_one_decimal` | Ends with the line `Total: $100.50` |
| `test_command_accepts_a_tip_with_decimals` | Ends with the line `Total: $1.13` |

Acceptance criteria:

- Given the arguments `100.00 3 10`, when `bill.py` runs as a script, then standard output is `Person 1: $36.67`, `Person 2: $36.67`, `Person 3: $36.66`, `Total: $110.00`, one per line, and the exit code is 0.
- Given `1.15 1 0`, when the command runs, then it prints `Person 1: $1.15`, then `Total: $1.15`.
- Given `100 1 0`, when the command runs, then it prints `Person 1: $100.00`, then `Total: $100.00`.
- Given `100.5 1 0`, when the command runs, then it prints `Person 1: $100.50`, then `Total: $100.50`.
- Given `1.00 1 12.5`, when the command runs, then it prints `Person 1: $1.13`, then `Total: $1.13`.
- Given `100.00 3`, when `bill.py` runs as a script, then standard error is the usage line alone, standard output is empty, and the exit code is 2.
- Given a total of `abc`, `$100`, `1,000`, `1e3`, `nan`, or `100.005`, when the command runs, then standard error is the line for a total that is not a number, and the exit code is 2.
- Given `-5 3 10`, when the command runs, then standard error is `Total must not be negative.`, and the exit code is 2.
- Given people of `abc` or `2.5`, when the command runs, then standard error is `People must be a whole number, like 3.`, and the exit code is 2.
- Given people of `0` or `-1`, when the command runs, then standard error is `People must be at least 1.`, and the exit code is 2.
- Given a tip of `abc` or `inf`, when the command runs, then standard error is `Tip must be a number, like 12.5.`, and the exit code is 2.
- Given a tip of `-1`, when the command runs, then standard error is `Tip must not be negative.`, and the exit code is 2.
- Given `100.00 0 abc`, when the command runs, then standard error is `People must be at least 1.` alone, and the exit code is 2.
- Given 1205 cents, when `format_cents` is called, then it returns `$12.05` (no-change).

## Constants

| Constant | Value | Unit | Placeholder? |
|---|---|---|---|
| `EXIT_BAD_INPUT` (new) | 2 | exit code | No |

The 100 cents in a dollar, the 100 in a percent, and the two decimals of a dollar amount are facts, not settings. They need no constant.

## Build order

1. Splitting the bill
2. The command (needs 1)

## Assumptions

The user left these open and took the recommendation. Each is a pick marked "assumed", and the user can overrule it.

- A total with more than two decimals is an error. If it were rounded instead, the check of its form and one criterion change.
- Numbers are plain digits. If people paste amounts like `$1,000.00`, the form of the total grows.
- Errors go to standard error. If another program must read them from standard output, every criterion for bad input changes.
- Nobody types a number with thousands of digits. Python refuses to convert those, and the command does not handle it.

## Try it

- [ ] Split a real bill, and judge whether the lines are clear enough to read out at the table.
- [ ] Make a few typing mistakes, and judge whether each message tells you what to fix.

## Picks

- Leftover cents: the first people pay one cent more each, so $110.00 for three is $36.67, $36.67, $36.66. Decision. Why: it is the most even split that is still predictable; given up: the people listed first always pay the extra. Rejected: one person pays all of it, because with 10 people that is up to 9 cents more; random people pay it, because the same command could print different results.
- Tip: a percent that may be a decimal, like 12.5.
- Rounding the tip: a fraction of a cent of tip rounds half up to a whole cent, before the tip is added to the total.
- Output: one line per person, `Person 1: $36.67`, numbered from 1, then a last line with the total including the tip, `Total: $110.00`. The total line was added after trying the feature.
- Bad input: zero or negative people, a negative total, a negative tip, or text that is not a number prints one line saying what is wrong and exits with code 2.
- Zero total or zero tip (assumed): both are valid.
- More people than cents (assumed): valid; the people left without a cent pay $0.00.
- Form of the total (assumed): dollars with at most two decimals, so `100`, `100.5`, and `100.00` are valid. More decimals are an error, not rounded.
- Form of the numbers (assumed): plain digits with an optional decimal point. A dollar sign, a thousands comma, an exponent, `nan`, and `inf` are not numbers here. People is a whole number, so `2.5` is an error.
- Wrong number of arguments (assumed): one line showing the usage, and exit code 2.
- Where errors go (assumed): to standard error, with nothing on standard output. When several values are wrong, only the first is reported, in the order total, people, tip.
- The function (assumed): `split_bill(total_cents, people, tip_percent)` in a new `bill.py`, next to the command. It returns the shares as a list in person order, and raises `ValueError` for zero or negative people, a negative total, or a negative tip. The tip is a `Decimal`, so the rounding is exact.
- Printing amounts (assumed): the command uses the existing `format_cents` as it is.
- Out (assumed): no line for the tip, no names for people, no upper limits.
