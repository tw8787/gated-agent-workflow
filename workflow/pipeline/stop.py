"""How unattended work ends: with a request to the user, whatever the reason."""


class Stop(Exception):
    """Ends the work. kind is the request to open (reporting/requests.py).

    expected is True when the work got where it was going, such as the end of a
    review, and False when something stopped it on the way.
    """

    def __init__(self, kind: str, message: str, expected: bool = False):
        super().__init__(message)
        self.kind = kind
        self.expected = expected
