from pathlib import Path

import pytest

from config import Config
from src import commands
from src.errors import APIError, SetupError
from src.models import BoardSettings, DisplaySettings, Memory
from tests.conftest import API_URL, Answer, FakeBackend, FakeDevice

LOGIN: tuple[str, str] = ("user@example.com", "correct password")
WIFI: tuple[str, str] = ("home", "wifi password")


@pytest.fixture
def firmware(tmp_path: Path) -> Path:
    path: Path = tmp_path / "firmware.bin"
    path.write_bytes(b"\xff" * 0x1000 + b"\xe9" + b"code")
    return path


@pytest.fixture
def registered(backend: FakeBackend, device: FakeDevice, board: BoardSettings, display: DisplaySettings) -> str:
    """
    Make the device set up, and return its board ID.
    """

    device.memory = Memory(board=board, display=display)
    backend.boards[board.board_id] = {"board_id": board.board_id, "last_seen_at": None}
    return board.board_id


def test_setup(backend: FakeBackend, device: FakeDevice, config: Config, firmware: Path, answer: Answer) -> None:
    answer(*LOGIN, " Kitchen ", "", *WIFI)
    commands.setup(device, config, firmware)

    board: BoardSettings | None = device.memory.board
    assert board is not None
    assert backend.boards[board.board_id]["name"] == "Kitchen"
    assert (board.wifi_ssid, board.wifi_password) == WIFI
    assert board.api_url == API_URL
    assert device.memory.display == DisplaySettings()
    assert device.firmware == firmware.read_bytes()
    assert backend.requests[-1] == "POST /users/logout"


def test_setup_of_larger_display(
        backend: FakeBackend, device: FakeDevice, config: Config, firmware: Path, answer: Answer,
) -> None:
    answer(*LOGIN, "", "n", "4", "2", "y", "1", "8", "", "", "", "y", "y", *WIFI)
    commands.setup(device, config, firmware)

    assert device.memory.display == DisplaySettings(
        columns=4, rows=2, from_left=True, rotation=1, brightness=8, serpentine=True,
    )


def test_setup_again(
        backend: FakeBackend, device: FakeDevice, config: Config, firmware: Path, answer: Answer, registered: str,
) -> None:
    answer("y", *LOGIN, "", "", *WIFI)
    commands.setup(device, config, firmware)

    assert device.memory.board is not None
    assert list(backend.boards) == [device.memory.board.board_id] != [registered]


def test_setup_again_is_refused(
        backend: FakeBackend, device: FakeDevice, config: Config, firmware: Path, answer: Answer, registered: str,
) -> None:
    memory: Memory = device.memory
    answer("")
    commands.setup(device, config, firmware)

    assert device.memory == memory
    assert backend.requests == []


def test_setup_again_without_firmware_keeps_board(
        backend: FakeBackend, device: FakeDevice, config: Config, answer: Answer, registered: str,
) -> None:
    answer("y")

    with pytest.raises(SetupError):
        commands.setup(device, config, None)

    assert registered in backend.boards


def test_board_does_not_connect(
        backend: FakeBackend, device: FakeDevice, config: Config, firmware: Path, answer: Answer, pauses: list[float],
) -> None:
    backend.boards_connect = False
    answer(*LOGIN, "", "", *WIFI, "n")

    with pytest.raises(SetupError):
        commands.setup(device, config, firmware)

    assert sum(pauses) >= config.connection_timeout
    assert backend.boards == {}
    assert device.memory == Memory(display=DisplaySettings())


def test_interrupted_setup_deletes_board(
        backend: FakeBackend,
        device: FakeDevice,
        config: Config,
        firmware: Path,
        answer: Answer,
        monkeypatch: pytest.MonkeyPatch,
) -> None:
    def interrupt(_: float) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(commands, "sleep", interrupt)
    answer(*LOGIN, "", "", *WIFI)

    with pytest.raises(KeyboardInterrupt):
        commands.setup(device, config, firmware)

    assert backend.boards == {}
    assert device.memory.board is None


def test_failed_write_deletes_board(
        backend: FakeBackend, device: FakeDevice, config: Config, firmware: Path, answer: Answer,
) -> None:
    device.fails_to_write = True
    answer(*LOGIN, "", "", *WIFI)

    with pytest.raises(SetupError):
        commands.setup(device, config, firmware)

    assert backend.boards == {}


def test_local_address_is_rejected(device: FakeDevice, config: Config, firmware: Path) -> None:
    for url in ("http://localhost:8000", "http://127.0.0.1:8000"):
        with pytest.raises(SetupError, match="cannot use"):
            commands.setup(device, config.model_copy(update={"api_url": url}), firmware)


def test_wrong_password(
        backend: FakeBackend, device: FakeDevice, config: Config, firmware: Path, answer: Answer,
) -> None:
    answer(*("user@example.com", "wrong password") * 3)

    with pytest.raises(APIError, match="Invalid email or password"):
        commands.setup(device, config, firmware)


def test_wrong_firmware(device: FakeDevice, config: Config, tmp_path: Path) -> None:
    path: Path = tmp_path / "page.html"

    for content in (b"<html>" * 1000, b"\xff" * 0x1000 + b"\xe9" + b"\0" * 0x210000):
        path.write_bytes(content)

        with pytest.raises(SetupError):
            commands.reflash(device, config, path)

    assert device.firmware is None


def test_reflash_keeps_memory(device: FakeDevice, config: Config, firmware: Path, registered: str) -> None:
    memory: Memory = device.memory
    commands.reflash(device, config, firmware)

    assert device.firmware is not None
    assert device.memory == memory


def test_reset_wifi(device: FakeDevice, answer: Answer, registered: str, board: BoardSettings) -> None:
    answer(*WIFI)
    commands.reset_wifi(device)

    assert device.memory.board == board.model_copy(update={"wifi_ssid": WIFI[0], "wifi_password": WIFI[1]})


def test_reset_display(device: FakeDevice, answer: Answer, registered: str, board: BoardSettings) -> None:
    answer("n", "1", "1", "n", "0", "3", "", "", "", "y")
    commands.reset_display(device)

    assert device.memory.board == board
    assert device.memory.display == DisplaySettings(columns=1, rows=1, brightness=3, pin_cs=4)


def test_commands_require_setup(device: FakeDevice) -> None:
    for command in (commands.reset_wifi, commands.reset_display, commands.unregister):
        with pytest.raises(SetupError, match="not set up"):
            command(device)


def test_unregister(
        backend: FakeBackend, device: FakeDevice, answer: Answer, registered: str, display: DisplaySettings,
) -> None:
    answer("y", *LOGIN)
    commands.unregister(device)

    assert backend.boards == {}
    assert device.memory == Memory(display=display)


def test_unregister_board_of_another_user(
        backend: FakeBackend, device: FakeDevice, answer: Answer, registered: str,
) -> None:
    backend.boards.clear()
    memory: Memory = device.memory
    answer("y", *LOGIN, "n")

    with pytest.raises(SetupError, match="not changed"):
        commands.unregister(device)

    assert device.memory == memory

    answer("y", *LOGIN, "y")
    commands.unregister(device)

    assert device.memory.board is None
