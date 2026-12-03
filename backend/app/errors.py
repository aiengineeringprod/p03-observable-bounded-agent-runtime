"""Domain error carrying an HTTP status and a stable, machine-readable code."""


class DomainError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class DependencyError(Exception):
    """A dependency (model or tool) failed. `code` is one of the DEPENDENCY_* codes."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message
