# Tasks: Feature 01: Split with a tip

Date: 2026-12-24
Spec: [spec](spec.md)

### task-01-split-bill: `split_bill` returns each person's share in whole cents, tip included, and refuses values out of range

- Acceptance:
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
- Spec section: [Splitting the bill](spec.md#splitting-the-bill); constants: none
- Tests: new in `tests/test_bill.py`: test_split_bill_gives_leftover_cents_to_the_first_people, test_split_bill_splits_evenly_without_a_tip, test_split_bill_rounds_half_a_cent_of_tip_up, test_split_bill_rounds_less_than_half_a_cent_of_tip_down, test_split_bill_keeps_every_digit_of_a_long_tip, test_split_bill_gives_zero_when_people_outnumber_cents, test_split_bill_gives_zero_shares_for_a_zero_total, test_split_bill_raises_for_a_negative_total, test_split_bill_raises_for_zero_people, test_split_bill_raises_for_negative_people, test_split_bill_raises_for_a_negative_tip. Changed: none
- Documentation to update: new file: docs/documentation/bill-splitting.md
- Status: Done
- Depends on: none
- Code files: bill.py

### task-02-command-prints-shares: `python bill.py <total> <people> <tip>` prints one line per person, then the total including the tip, for good input

- Acceptance:
  - Given the arguments `100.00 3 10`, when `bill.py` runs as a script, then standard output is `Person 1: $36.67`, `Person 2: $36.67`, `Person 3: $36.66`, `Total: $110.00`, one per line, and the exit code is 0.
  - Given `1.15 1 0`, when the command runs, then it prints `Person 1: $1.15`, then `Total: $1.15`.
  - Given `100 1 0`, when the command runs, then it prints `Person 1: $100.00`, then `Total: $100.00`.
  - Given `100.5 1 0`, when the command runs, then it prints `Person 1: $100.50`, then `Total: $100.50`.
  - Given `1.00 1 12.5`, when the command runs, then it prints `Person 1: $1.13`, then `Total: $1.13`.
  - Given 1205 cents, when `format_cents` is called, then it returns `$12.05` (no-change).
- Spec section: [The command](spec.md#the-command); constants: none
- Tests: new in `tests/test_bill.py`: test_script_prints_one_line_per_person, test_command_keeps_the_cents_of_a_total_exact, test_command_accepts_a_total_without_decimals, test_command_accepts_a_total_with_one_decimal, test_command_accepts_a_tip_with_decimals. Changed in `tests/test_bill.py`: the same five, which exist by now (each expects the `Total:` line of its criterion as the last line). The (no-change) criterion already has its test in `tests/test_money.py`, which stays as it is
- Documentation to update: docs/documentation/bill-splitting.md
- Status: Done
- Depends on: task-01-split-bill
- Code files: bill.py
- Feedback (1): I also want a last line with the total including the tip, like `Total: $110.00`.

### task-03-command-refuses-bad-input: Bad input to the command prints one line saying what is wrong and exits with code 2

- Acceptance:
  - Given `100.00 3`, when `bill.py` runs as a script, then standard error is the usage line alone, standard output is empty, and the exit code is 2.
  - Given a total of `abc`, `$100`, `1,000`, `1e3`, `nan`, or `100.005`, when the command runs, then standard error is the line for a total that is not a number, and the exit code is 2.
  - Given `-5 3 10`, when the command runs, then standard error is `Total must not be negative.`, and the exit code is 2.
  - Given people of `abc` or `2.5`, when the command runs, then standard error is `People must be a whole number, like 3.`, and the exit code is 2.
  - Given people of `0` or `-1`, when the command runs, then standard error is `People must be at least 1.`, and the exit code is 2.
  - Given a tip of `abc` or `inf`, when the command runs, then standard error is `Tip must be a number, like 12.5.`, and the exit code is 2.
  - Given a tip of `-1`, when the command runs, then standard error is `Tip must not be negative.`, and the exit code is 2.
  - Given `100.00 0 abc`, when the command runs, then standard error is `People must be at least 1.` alone, and the exit code is 2.
- Spec section: [The command](spec.md#the-command); constants: EXIT_BAD_INPUT (new)
- Tests: new in `tests/test_bill.py`: test_script_prints_the_usage_for_a_missing_argument, test_command_refuses_a_total_that_is_not_a_number, test_command_refuses_a_negative_total, test_command_refuses_people_that_are_not_a_whole_number, test_command_refuses_people_below_one, test_command_refuses_a_tip_that_is_not_a_number, test_command_refuses_a_negative_tip, test_command_reports_only_the_first_problem. Changed: none
- Documentation to update: docs/documentation/bill-splitting.md
- Status: Done
- Depends on: task-02-command-prints-shares
- Code files: bill.py
