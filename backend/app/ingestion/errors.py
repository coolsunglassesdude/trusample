"""Errors whose code and message are safe to show to the researcher."""


class IngestionError(Exception):
    def __init__(self, code: str, message: str, *, server_fault: bool = False):
        super().__init__(code)
        self.code = code
        self.message = message
        self.server_fault = server_fault


class ParseError(Exception):
    """The stored original could not be read. Code and message are researcher-safe."""

    def __init__(self, message: str, code: str = "file_unreadable"):
        super().__init__(message)
        self.code = code

    @classmethod
    def too_long(cls, max_characters: int) -> "ParseError":
        return cls(
            f"The document has more than {max_characters:,} characters, so its text "
            "was not extracted.",
            "document_too_large",
        )
