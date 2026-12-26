"""Errors whose code and message are safe to show to the researcher."""


class IngestionError(Exception):
    def __init__(self, code: str, message: str, *, server_fault: bool = False):
        super().__init__(code)
        self.code = code
        self.message = message
        self.server_fault = server_fault


class ParseError(Exception):
    """The stored original could not be read. The message is researcher-safe."""
