import httpx
import pytest

from src.api import APIClient
from src.errors import APIError
from tests.conftest import API_URL, FakeBackend


@pytest.fixture
def api(backend: FakeBackend) -> APIClient:
    client: APIClient = APIClient(API_URL, client=httpx.Client(transport=httpx.MockTransport(backend.handle)))
    client.login("user@example.com", "correct password")
    return client


def test_expired_token_is_refreshed(api: APIClient, backend: FakeBackend) -> None:
    assert api._tokens is not None
    backend.expired_tokens.add(f"Bearer {api._tokens['access_token']}")

    board_id, _ = api.create_board(None)

    assert board_id in backend.boards
    assert backend.requests == ["POST /users/login", "POST /boards", "POST /users/refresh", "POST /boards"]


def test_rate_limit(api: APIClient, backend: FakeBackend, pauses: list[float]) -> None:
    backend.rate_limited = 2
    api.create_board(None)

    assert pauses == [7, 7]


def test_error_messages() -> None:
    responses: list[tuple[httpx.Response, str]] = [
        (httpx.Response(401, json={"detail": "Invalid email or password"}), "Invalid email or password"),
        (
            httpx.Response(422, json={"detail": [{"loc": ["body", "password"], "msg": "Too short", "input": "secret"}]}),
            "password: Too short",
        ),
        (httpx.Response(502, text="<html>"), "Server responded with 502"),
    ]

    for response, message in responses:
        client: APIClient = APIClient(API_URL, client=httpx.Client(transport=httpx.MockTransport(lambda _: response)))

        with pytest.raises(APIError) as caught:
            client.login("user@example.com", "secret")

        assert str(caught.value) == message
        assert caught.value.status == response.status_code


def test_unavailable_server() -> None:
    def fail(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    client: APIClient = APIClient(API_URL, client=httpx.Client(transport=httpx.MockTransport(fail)))

    with pytest.raises(APIError) as caught:
        client.login("user@example.com", "secret")

    assert caught.value.is_temporary
