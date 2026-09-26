class AccountError(Exception):
    """Base for every domain error this service raises."""


class ValidationFailedError(AccountError):
    """One or more fields failed validation.

    `errors` matches the dm-surface's `{field: [message, ...]}` shape exactly.
    """

    def __init__(self, errors: dict[str, list[str]]) -> None:
        self.errors = errors
        super().__init__(str(errors))


class ActivationTokenInvalidError(AccountError):
    """Token doesn't exist, is expired, or was already used.

    All three are indistinguishable on the wire, matching dm (410 Gone).
    """


class WrongCredentialsError(AccountError):
    """Wrong login, wrong password, or account not in a loginable state.

    `field` and `message` match dm's exact wire shape (see Task 10).
    """

    def __init__(self, field: str, message: str) -> None:
        self.field = field
        self.message = message
        super().__init__(message)


class ForbiddenError(AccountError):
    """Account exists but is banned/inactive/removed -- 403, not a validation error."""

    def __init__(self, detail: str) -> None:
        self.detail = detail
        super().__init__(detail)


class UnauthenticatedError(AccountError):
    """No valid session for this request -- 401."""
