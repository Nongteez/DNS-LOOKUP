"""Errors whose message is safe and useful to show to the user."""


class AppError(Exception):
    """Base class for expected failures."""


class ValidationError(AppError):
    """User input cannot be accepted."""


class ConfirmationRequired(ValidationError):
    """Domain names would leave for a public DNS server without the user's consent."""

    def __init__(self) -> None:
        super().__init__("Confirm first that these domains may be sent to public DNS servers.")


class StorageError(AppError):
    """Local data cannot be read or written."""


class ImportFileError(AppError):
    """An import file cannot be read safely."""


class ExportError(AppError):
    """A report cannot be written."""
