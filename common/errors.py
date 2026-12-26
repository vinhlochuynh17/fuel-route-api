"""Errors any app can raise. Each has a stable code; the HTTP layer chooses the status."""


class AppError(Exception):
    code = "INTERNAL_ERROR"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class InvalidRequestError(AppError):
    code = "INVALID_REQUEST"


class RateLimitedError(AppError):
    code = "RATE_LIMITED"


class NotReadyError(AppError):
    code = "SERVICE_NOT_READY"
