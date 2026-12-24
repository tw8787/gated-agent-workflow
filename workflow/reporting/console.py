"""Progress lines for the terminal the work was started from."""

from datetime import datetime


def say(message: str) -> None:
    """Prints the time and a message."""
    print(f"{datetime.now():%H:%M}  {message}", flush=True)
