"""The commands of the image. Each module has `run(args)` and is loaded when it is asked for."""

OK = 0
UNEXPECTED = 1
USAGE = 2
CONFIGURATION = 3
REFUSED = 4
UNAVAILABLE = 5
PENDING = 6


class Refused(Exception):
    """A command that will not run.

    `code` is the exit status, and `reason` is the fixed word that is printed.
    """

    def __init__(self, code: int, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason
