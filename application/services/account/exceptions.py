from application.services.dm.problems import UNAUTHENTICATED, DmBadRequestError, DmError, DmValidationError


class ValidationFailedError(DmValidationError):
    """`errors` keyed by dm's property names: `{"Login": ["Taken"]}`."""


class ActivationTokenInvalidError(DmError):
    """Unknown, expired or used token: one 410 for all three, as in dm."""

    def __init__(self) -> None:
        super().__init__(410, "Activation token is invalid! Address the technical support for further assistance")


class WrongCredentialsError(DmBadRequestError):
    """Wrong login or password: dm reports both under `login`."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__({field: [message]})
        self.field = field
        self.message = message


class ForbiddenError(DmError):
    """Banned, inactive or removed account: 403."""

    def __init__(self, detail: str) -> None:
        super().__init__(403, detail)
        self.detail = detail


class UnauthenticatedError(DmError):
    """No valid session: 401."""

    def __init__(self) -> None:
        super().__init__(401, UNAUTHENTICATED)
