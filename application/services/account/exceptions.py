class AccountError(Exception):
    """Base of the domain errors of the account service."""


class ValidationFailedError(AccountError):
    """`errors` in dm's shape: `{field: [message, ...]}`."""

    def __init__(self, errors: dict[str, list[str]]) -> None:
        self.errors = errors
        super().__init__(str(errors))


class ActivationTokenInvalidError(AccountError):
    """Unknown, expired or used token: one 410 for all three, as in dm."""


class WrongCredentialsError(AccountError):
    """Wrong login or password; `field` and `message` as dm sends them."""

    def __init__(self, field: str, message: str) -> None:
        self.field = field
        self.message = message
        super().__init__(message)


class ForbiddenError(AccountError):
    """Banned, inactive or removed account: 403."""

    def __init__(self, detail: str) -> None:
        self.detail = detail
        super().__init__(detail)


class UnauthenticatedError(AccountError):
    """No valid session: 401."""
