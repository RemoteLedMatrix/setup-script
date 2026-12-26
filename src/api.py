from http import HTTPStatus
from time import sleep
from typing import Any, Final, Self

from httpx import Client, HTTPError, Response

from src.errors import APIError

_MAX_ATTEMPTS: Final[int] = 3


class APIClient:
    """
    Client of the backend API on behalf of a user.
    """

    def __init__(
            self,
            api_url: str,
            *,
            client: Client | None = None,
    ) -> None:
        """
        Initialize the client.

        :param api_url: Backend address without /api/v1.
        :param client: HTTP client, created by default.
        """

        self._api_url: str = api_url
        self._client: Client = client if client is not None else Client(timeout=15)
        self._tokens: dict[str, Any] | None = None

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.logout()
        self._client.close()

    def login(self, email: str, password: str) -> None:
        """
        Log in, the other requests require it.

        :param email: User email.
        :param password: User password.
        :raises APIError: If the request failed.
        """

        self._tokens = self._send(
            "POST",
            "/users/login",
            json={"email": email, "password": password},
        ).json()

    def logout(self) -> None:
        """
        Revoke the session. Errors are ignored: the session expires anyway.
        """

        if self._tokens is None:
            return

        try:
            self._send("POST", "/users/logout", json={"refresh_token": self._tokens["refresh_token"]})
        except APIError:
            pass

        self._tokens = None

    def create_board(self, name: str | None) -> tuple[str, str]:
        """
        Create a board.

        :param name: Display name.
        :return: Board ID and token.
        :raises APIError: If the request failed.
        """

        credentials: dict[str, Any] = self._send_authorized("POST", "/boards", json={"name": name}).json()
        return credentials["board"]["board_id"], credentials["token"]

    def was_seen(self, board_id: str) -> bool:
        """
        Check whether a board has ever connected to the backend.

        :param board_id: Board ID.
        :return: True if it has, False otherwise.
        :raises APIError: If the request failed.
        """

        return self._send_authorized("GET", f"/boards/{board_id}").json()["last_seen_at"] is not None

    def delete_board(self, board_id: str) -> bool:
        """
        Delete a board.

        :param board_id: Board ID.
        :return: False if the board does not exist or belongs to another user, True otherwise.
        :raises APIError: If the request failed.
        """

        try:
            self._send_authorized("DELETE", f"/boards/{board_id}")
        except APIError as error:
            if error.status == HTTPStatus.NOT_FOUND:
                return False

            raise

        return True

    def _send_authorized(self, method: str, path: str, *, json: Any = None) -> Response:
        """
        Send a request with the access token, and refresh the token if it is expired.

        :param method: HTTP method.
        :param path: Path after /api/v1.
        :param json: Request body.
        :return: Successful response.
        :raises APIError: If the request failed.
        """

        if self._tokens is None:
            raise APIError("Not logged in")

        try:
            return self._send(method, path, json=json, token=self._tokens["access_token"])
        except APIError as error:
            if error.status != HTTPStatus.UNAUTHORIZED:
                raise

        self._tokens = self._send(
            "POST",
            "/users/refresh",
            json={"refresh_token": self._tokens["refresh_token"]},
        ).json()

        return self._send(method, path, json=json, token=self._tokens["access_token"])

    def _send(self, method: str, path: str, *, json: Any = None, token: str | None = None) -> Response:
        """
        Send a request, and repeat it if the rate limit is exceeded.

        :param method: HTTP method.
        :param path: Path after /api/v1.
        :param json: Request body.
        :param token: Access token.
        :return: Successful response.
        :raises APIError: If the request failed.
        """

        attempt: int = 1

        while True:
            try:
                response: Response = self._client.request(
                    method,
                    f"{self._api_url}/api/v1{path}",
                    json=json,
                    headers={"Authorization": f"Bearer {token}"} if token is not None else None,
                )
            except HTTPError as error:
                raise APIError(f"Cannot reach {self._api_url}: {error}") from error

            if response.status_code != HTTPStatus.TOO_MANY_REQUESTS or attempt == _MAX_ATTEMPTS:
                break

            sleep(int(response.headers.get("Retry-After", 10)))
            attempt += 1

        if not response.is_success:
            raise APIError(_error_message(response), status=response.status_code)

        return response


def _error_message(response: Response) -> str:
    """
    Get a readable message from an error response.

    :param response: Response of the backend or a load balancer.
    :return: Message without the submitted values, as they may contain a password.
    """

    try:
        detail: Any = response.json()["detail"]
    except (ValueError, KeyError, TypeError):
        detail = None

    if isinstance(detail, str):
        return detail

    if isinstance(detail, list):
        return "; ".join(f"{issue['loc'][-1]}: {issue['msg']}" for issue in detail)

    return f"Server responded with {response.status_code}"
