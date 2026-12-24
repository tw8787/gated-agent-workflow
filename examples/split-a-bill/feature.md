# Feature 01: Split with a tip

Last modified: 2026-12-24
Purpose: A group can see what each person pays, tip included, and the shares add up to the exact total.

## Scope in

- A function that takes a total in cents, a number of people, and a tip in percent, and returns each person's share in cents.
- The shares MUST add up to the total with its tip, to the cent.
- A command, `python bill.py <total> <people> <tip>`, that prints one line per person.

## Scope out

- Splitting by item.
- Other currencies.

## Done criteria

- `python bill.py 100.00 3 10` prints three shares that add up to $110.00.
