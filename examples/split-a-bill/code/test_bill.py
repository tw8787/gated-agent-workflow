import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

import bill
from bill import split_bill

SCRIPT = Path(__file__).parents[1] / "bill.py"


def test_split_bill_gives_leftover_cents_to_the_first_people():
    tip = Decimal("10")

    shares = split_bill(10000, 3, tip)

    assert shares == [3667, 3667, 3666]


def test_split_bill_splits_evenly_without_a_tip():
    tip = Decimal("0")

    shares = split_bill(1000, 4, tip)

    assert shares == [250, 250, 250, 250]


def test_split_bill_rounds_half_a_cent_of_tip_up():
    tip = Decimal("12.5")

    shares = split_bill(100, 1, tip)

    assert shares == [113]


def test_split_bill_rounds_less_than_half_a_cent_of_tip_down():
    tip = Decimal("1")

    shares = split_bill(49, 1, tip)

    assert shares == [49]


def test_split_bill_keeps_every_digit_of_a_long_tip():
    tip = Decimal("0.4999999999999999999999999999999")

    shares = split_bill(100, 1, tip)

    assert shares == [100]


def test_split_bill_gives_zero_when_people_outnumber_cents():
    tip = Decimal("0")

    shares = split_bill(2, 3, tip)

    assert shares == [1, 1, 0]


def test_split_bill_gives_zero_shares_for_a_zero_total():
    tip = Decimal("10")

    shares = split_bill(0, 2, tip)

    assert shares == [0, 0]


def test_split_bill_raises_for_a_negative_total():
    tip = Decimal("0")

    with pytest.raises(ValueError) as error:
        split_bill(-1, 1, tip)

    assert str(error.value) == "Total must not be negative."


def test_split_bill_raises_for_zero_people():
    tip = Decimal("0")

    with pytest.raises(ValueError) as error:
        split_bill(100, 0, tip)

    assert str(error.value) == "People must be at least 1."


def test_split_bill_raises_for_negative_people():
    tip = Decimal("0")

    with pytest.raises(ValueError) as error:
        split_bill(100, -1, tip)

    assert str(error.value) == "People must be at least 1."


def test_split_bill_raises_for_a_negative_tip():
    tip = Decimal("-0.5")

    with pytest.raises(ValueError) as error:
        split_bill(100, 1, tip)

    assert str(error.value) == "Tip must not be negative."


@pytest.mark.parametrize(
    ("total_cents", "people", "message"),
    [
        (-1, 0, "Total must not be negative."),
        (100, 0, "People must be at least 1."),
    ],
)
def test_split_bill_reports_only_the_first_bad_value(total_cents, people, message):
    tip = Decimal("-1")

    with pytest.raises(ValueError) as error:
        split_bill(total_cents, people, tip)

    assert str(error.value) == message


def test_script_prints_one_line_per_person():
    command = [sys.executable, str(SCRIPT), "100.00", "3", "10"]

    result = subprocess.run(command, capture_output=True, text=True)

    lines = ["Person 1: $36.67", "Person 2: $36.67", "Person 3: $36.66", "Total: $110.00"]
    assert result.stdout == "\n".join(lines) + "\n"
    assert result.returncode == 0


def test_command_keeps_the_cents_of_a_total_exact(capsys):
    arguments = ["1.15", "1", "0"]

    bill.main(arguments)

    assert capsys.readouterr().out == "Person 1: $1.15\nTotal: $1.15\n"


def test_command_accepts_a_total_without_decimals(capsys):
    arguments = ["100", "1", "0"]

    bill.main(arguments)

    assert capsys.readouterr().out == "Person 1: $100.00\nTotal: $100.00\n"


def test_command_accepts_a_total_with_one_decimal(capsys):
    arguments = ["100.5", "1", "0"]

    bill.main(arguments)

    assert capsys.readouterr().out == "Person 1: $100.50\nTotal: $100.50\n"


def test_command_accepts_a_tip_with_decimals(capsys):
    arguments = ["1.00", "1", "12.5"]

    bill.main(arguments)

    assert capsys.readouterr().out == "Person 1: $1.13\nTotal: $1.13\n"


USAGE_LINE = "Usage: python bill.py <total> <people> <tip>\n"


@pytest.mark.parametrize("arguments", [["100.00", "3"], ["100.00", "3", "10", "1"]])
def test_script_prints_the_usage_for_a_missing_argument(arguments):
    command = [sys.executable, str(SCRIPT), *arguments]

    result = subprocess.run(command, capture_output=True, text=True)

    assert result.stderr == USAGE_LINE
    assert result.stdout == ""
    assert result.returncode == 2


@pytest.mark.parametrize(
    "total",
    ["abc", "$100", "1,000", "1e3", "nan", "100.005"]
    + ["+5", " 5", "5\n", ".5", "5.", "", "\u0665"],
)
def test_command_refuses_a_total_that_is_not_a_number(capsys, total):
    arguments = [total, "3", "10"]

    exit_code = bill.main(arguments)

    line = "Total must be a number with at most two decimals, like 100.00.\n"
    assert capsys.readouterr() == ("", line)
    assert exit_code == 2


def test_command_refuses_a_negative_total(capsys):
    arguments = ["-5", "3", "10"]

    exit_code = bill.main(arguments)

    assert capsys.readouterr() == ("", "Total must not be negative.\n")
    assert exit_code == 2


@pytest.mark.parametrize("people", ["abc", "2.5", "3.0", "+3", " 3"])
def test_command_refuses_people_that_are_not_a_whole_number(capsys, people):
    arguments = ["100.00", people, "10"]

    exit_code = bill.main(arguments)

    assert capsys.readouterr() == ("", "People must be a whole number, like 3.\n")
    assert exit_code == 2


@pytest.mark.parametrize("people", ["0", "-1"])
def test_command_refuses_people_below_one(capsys, people):
    arguments = ["100.00", people, "10"]

    exit_code = bill.main(arguments)

    assert capsys.readouterr() == ("", "People must be at least 1.\n")
    assert exit_code == 2


@pytest.mark.parametrize("tip", ["abc", "inf", "1e3", "+5", ".5"])
def test_command_refuses_a_tip_that_is_not_a_number(capsys, tip):
    arguments = ["100.00", "3", tip]

    exit_code = bill.main(arguments)

    assert capsys.readouterr() == ("", "Tip must be a number, like 12.5.\n")
    assert exit_code == 2


def test_command_refuses_a_negative_tip(capsys):
    arguments = ["100.00", "3", "-1"]

    exit_code = bill.main(arguments)

    assert capsys.readouterr() == ("", "Tip must not be negative.\n")
    assert exit_code == 2


def test_command_reports_only_the_first_problem(capsys):
    arguments = ["100.00", "0", "abc"]

    exit_code = bill.main(arguments)

    assert capsys.readouterr() == ("", "People must be at least 1.\n")
    assert exit_code == 2
