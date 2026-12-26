"""Errors whose code and message are safe to show to the researcher."""


class BrainError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(code)
        self.code = code
        self.message = message


class NotFoundError(BrainError):
    """The item does not exist, or belongs to another project."""


class ConflictError(BrainError):
    """The request is valid but not allowed in the current state."""


class InvalidError(BrainError):
    """The submitted content is not acceptable."""
