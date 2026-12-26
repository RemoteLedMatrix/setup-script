import json
from base64 import b64encode
from typing import Any, Callable, Iterator
from uuid import uuid4

import httpx
import pytest

from config import Config
from src import api, commands
from src.api import APIClient
from src.errors import SetupError
from src.models import BoardSettings, DisplaySettings, Memory

API_URL: str = "http://backend.test"

type Answer = Callable[..., None]


class FakeBackend:
    """
    Backend which keeps boards in memory.
    """

    def __init__(self) -> None:
        self.boards: dict[str, dict[str, Any]] = {}
        self.requests: list[str] = []
        self.password: str = "correct password"
        self.boards_connect: bool = True
        self.expired_tokens: set[str] = set()
        self.rate_limited: int = 0

    def handle(self, request: httpx.Request) -> httpx.Response:
        path: str = request.url.path.removeprefix("/api/v1")
        body: dict[str, Any] = json.loads(request.content) if request.content else {}
        self.requests.append(f"{request.method} {path}")

        if self.rate_limited > 0:
            self.rate_limited -= 1
            return httpx.Response(429, headers={"Retry-After": "7"}, json={"detail": "Too Many Requests"})

        if path == "/users/login" and body["password"] != self.password:
            return httpx.Response(401, json={"detail": "Invalid email or password"})

        if path in ("/users/login", "/users/refresh"):
            return httpx.Response(200, json={"access_token": f"access-{uuid4()}", "refresh_token": "refresh"})

        if path == "/users/logout":
            return httpx.Response(204)

        if request.headers["Authorization"] in self.expired_tokens:
            return httpx.Response(401, json={"detail": "Access token expired"})

        if path == "/boards":
            board: dict[str, Any] = {
                "board_id": str(uuid4()),
                "name": body["name"],
                "last_seen_at": "2026-12-18T09:17:41Z" if self.boards_connect else None,
            }
            self.boards[board["board_id"]] = board
            return httpx.Response(201, json={"board": board, "token": b64encode(b"token").decode()})

        board_id: str = path.removeprefix("/boards/")

        if board_id not in self.boards:
            return httpx.Response(404, json={"detail": "Board not found"})

        if request.method == "DELETE":
            del self.boards[board_id]
            return httpx.Response(204)

        return httpx.Response(200, json=self.boards[board_id])


class FakeDevice:
    """
    Board which keeps its memory in an attribute.
    """

    def __init__(self) -> None:
        self.memory: Memory = Memory()
        self.firmware: bytes | None = None
        self.fails_to_write: bool = False

    def read_memory(self) -> Memory:
        return self.memory

    def write_memory(self, memory: Memory) -> None:
        if self.fails_to_write:
            raise SetupError("Cannot access the board")

        self.memory = memory

    def write_firmware(self, firmware: bytes) -> None:
        self.firmware = firmware


@pytest.fixture
def backend(monkeypatch: pytest.MonkeyPatch) -> FakeBackend:
    backend: FakeBackend = FakeBackend()

    def create_client(api_url: str) -> APIClient:
        return APIClient(api_url, client=httpx.Client(transport=httpx.MockTransport(backend.handle)))

    monkeypatch.setattr(commands, "APIClient", create_client)
    return backend


@pytest.fixture
def device() -> FakeDevice:
    return FakeDevice()


@pytest.fixture(autouse=True)
def pauses(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """
    Skip pauses: the time goes forward immediately.
    """

    pauses: list[float] = []

    monkeypatch.setattr(commands, "sleep", pauses.append)
    monkeypatch.setattr(commands, "monotonic", lambda: sum(pauses))
    monkeypatch.setattr(api, "sleep", pauses.append)
    return pauses


@pytest.fixture
def answer(monkeypatch: pytest.MonkeyPatch) -> Iterator[Answer]:
    """
    Set answers to the following questions. All of them must be used by the end of the test.
    """

    answers: list[str] = []

    def reply(_: str) -> str:
        assert answers, "unexpected question"
        return answers.pop(0)

    monkeypatch.setattr("builtins.input", reply)
    monkeypatch.setattr("src.prompts.getpass", reply)

    yield lambda *values: answers.extend(values)

    assert not answers, "unused answers"


@pytest.fixture
def config() -> Config:
    return Config(
        _env_file=None,
        api_url=API_URL,
        mqtt_uri="mqtt://broker.test:1883",
        mqtt_authorizer="",
    )


@pytest.fixture
def display() -> DisplaySettings:
    return DisplaySettings(columns=4, rows=2, rotation=3, from_left=True, serpentine=True, brightness=15, pin_cs=4)


@pytest.fixture
def board() -> BoardSettings:
    return BoardSettings(
        board_id="01a28871-5faa-71c0-aa1b-a07fae876cdd",
        token="hV3nQ8rT1yU6iO0pA5sD2fG7jK4lZ9xCvB-mWqE_RtY",
        wifi_ssid="Дом, 2.4 GHz",
        wifi_password='pass"word, with\\symbols',
        api_url=API_URL,
        mqtt_uri="mqtts://prefix-ats.iot.eu-north-1.amazonaws.com:443",
        mqtt_authorizer="board-auth",
    )
