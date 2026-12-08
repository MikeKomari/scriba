"""Errors the API turns into problem+json answers. Messages never quote document content."""

from __future__ import annotations


class AppError(Exception):
    status = 400
    title = "Bad request"

    def __init__(self, detail: str, errors: list[dict[str, str]] | None = None) -> None:
        super().__init__(detail)
        self.detail = detail
        self.errors = errors or []


class NotFound(AppError):
    status, title = 404, "Not found"


class Conflict(AppError):
    status, title = 409, "Conflict"


class TooLarge(AppError):
    status, title = 413, "File too large"


class Unsupported(AppError):
    status, title = 415, "Unsupported file type"


class Invalid(AppError):
    status, title = 422, "Unprocessable content"


class LimitReached(AppError):
    status, title = 429, "Daily limit reached"
