class SetupError(Exception):
    """
    Expected error, its message is shown to the user.
    """


class APIError(SetupError):
    """
    Backend rejected a request or is unavailable.
    """

    def __init__(
            self,
            message: str,
            *,
            status: int | None = None,
    ) -> None:
        """
        Initialize the error.

        :param message: Description of the error.
        :param status: HTTP status code, None if there was no response.
        """

        super().__init__(message)

        self.status: int | None = status

    @property
    def is_temporary(self) -> bool:
        """
        Whether the same request may succeed later.
        """

        return self.status is None or self.status == 429 or self.status >= 500
