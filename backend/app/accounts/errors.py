"""Errors that only accounts have. ``app/api/errors.py`` answers with their status."""

from app.project_brain.errors import BrainError


class AccountError(BrainError):
    status = 400


class NotSignedInError(AccountError):
    status = 401


class NotAllowedError(AccountError):
    status = 403


class TooManyAttemptsError(AccountError):
    status = 429


class NotAvailableError(AccountError):
    status = 503
