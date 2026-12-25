"""Errors whose message is safe and useful to show to the user."""


class AppError(Exception):
    """Base class for expected failures."""


class ValidationError(AppError):
    """User input cannot be accepted."""


class StorageError(AppError):
    """Local data cannot be read or written."""


class ImportFileError(AppError):
    """An import file cannot be read safely."""


class ExportError(AppError):
    """A report cannot be written."""
