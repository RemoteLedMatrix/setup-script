from os import urandom

import pytest
from pydantic import ValidationError

from src import nvs
from src.models import BoardSettings, DisplaySettings, Memory, WifiSettings


def test_round_trip(board: BoardSettings, display: DisplaySettings) -> None:
    for memory in (Memory(board=board, display=display), Memory(display=display), Memory()):
        image: bytes = nvs.encode(memory)

        assert len(image) == nvs.NVS_SIZE
        assert nvs.decode(image) == memory


def test_empty_strings_are_kept(board: BoardSettings, display: DisplaySettings) -> None:
    board = board.model_copy(update={"wifi_password": "", "mqtt_authorizer": ""})

    assert nvs.decode(nvs.encode(Memory(board=board, display=display))).board == board


def test_longest_values_fit(board: BoardSettings, display: DisplaySettings) -> None:
    board = board.model_copy(update={
        "wifi_ssid": "s" * 32,
        "wifi_password": "p" * 64,
        "api_url": "https://" + "a" * 1000,
        "mqtt_uri": "mqtts://" + "m" * 1000,
    })

    assert nvs.decode(nvs.encode(Memory(board=board, display=display))).board == board


def test_foreign_data_is_ignored() -> None:
    for image in (b"\xff" * nvs.NVS_SIZE, b"\0" * nvs.NVS_SIZE, urandom(nvs.NVS_SIZE), b""):
        assert nvs.decode(image) == Memory()


def test_damaged_value_is_ignored(board: BoardSettings, display: DisplaySettings) -> None:
    image: bytes = nvs.encode(Memory(board=board, display=display)).replace(board.token.encode()[:8], b"damaged!")

    assert nvs.decode(image) == Memory(display=display)


def test_keys_fit_into_nvs_limit() -> None:
    for key in (*BoardSettings.model_fields, *DisplaySettings.model_fields):
        assert len(key) <= 15


@pytest.mark.parametrize("values", [
    {"pin_din": 34},
    {"pin_din": 5, "pin_cs": 5},
    {"columns": 0},
    {"rotation": 4},
])
def test_invalid_display(values: dict[str, int]) -> None:
    with pytest.raises(ValidationError):
        DisplaySettings.model_validate(values)


@pytest.mark.parametrize(("ssid", "password"), [("", "password"), ("я" * 17, "password"), ("home", "short")])
def test_invalid_wifi(ssid: str, password: str) -> None:
    with pytest.raises(ValidationError):
        WifiSettings(wifi_ssid=ssid, wifi_password=password)
