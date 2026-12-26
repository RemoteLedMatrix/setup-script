from typing import Annotated, Final, Self

from pydantic import AfterValidator, BaseModel, Field, model_validator

OUTPUT_PINS: Final[frozenset[int]] = frozenset({2, 4, 5, *range(13, 20), 21, 22, 23, 25, 26, 27, 32, 33})
"""
ESP32 pins which can drive the display. The others are input-only, or are used by the flash memory, UART and boot modes.
"""


def _check_pin(pin: int) -> int:
    """
    Check that a pin can be used for the display.

    :param pin: GPIO number.
    :return: The same number.
    :raises ValueError: If the pin is not suitable.
    """

    if pin not in OUTPUT_PINS:
        raise ValueError(f"must be one of {', '.join(map(str, sorted(OUTPUT_PINS)))}")

    return pin


Pin = Annotated[int, AfterValidator(_check_pin)]


class DisplaySettings(BaseModel):
    """
    Arrangement and connection of the MAX7219 modules. Field names are the keys in the memory of the board.
    """

    columns: int = Field(default=2, ge=1, le=32)
    """
    Number of 8x8 modules in a row.
    """

    rows: int = Field(default=1, ge=1, le=32)
    """
    Number of rows of modules.
    """

    rotation: int = Field(default=0, ge=0, le=3)
    """
    How modules are turned clockwise, in quarters. FC-16 modules need 0.
    """

    from_left: bool = False
    """
    Whether the first module of the chain is on the left. FC-16 modules have their input on the right.
    """

    serpentine: bool = False
    """
    Whether the chain turns back in every other row, whose modules are therefore upside down.
    """

    brightness: int = Field(default=1, ge=0, le=15)
    """
    LED brightness.
    """

    pin_din: Pin = 23
    """
    GPIO connected to DIN.
    """

    pin_clk: Pin = 18
    """
    GPIO connected to CLK.
    """

    pin_cs: Pin = 5
    """
    GPIO connected to CS.
    """

    @model_validator(mode="after")
    def _check_pins_differ(self) -> Self:
        if len({self.pin_din, self.pin_clk, self.pin_cs}) < 3:
            raise ValueError("DIN, CLK and CS must be connected to different pins")

        return self


class WifiSettings(BaseModel):
    """
    Wi-Fi credentials. Field names are the keys in the memory of the board.
    """

    wifi_ssid: str
    """
    Network name.
    """

    wifi_password: str
    """
    Network password, empty for an open network.
    """

    @model_validator(mode="after")
    def _check_lengths(self) -> Self:
        if not 1 <= len(self.wifi_ssid.encode()) <= 32:
            raise ValueError("Network name must contain from 1 to 32 bytes")

        if self.wifi_password and not 8 <= len(self.wifi_password.encode()) <= 64:
            raise ValueError("Password must contain from 8 to 64 bytes, or be empty for an open network")

        return self


class BoardSettings(WifiSettings):
    """
    Settings of a registered board. Field names are the keys in the memory of the board.
    """

    board_id: str
    """
    Board ID.
    """

    token: str
    """
    Board token.
    """

    api_url: str
    """
    Backend address without /api/v1.
    """

    mqtt_uri: str
    """
    MQTT broker address.
    """

    mqtt_authorizer: str
    """
    Name of the IoT Core custom authorizer, empty for other brokers.
    """


class Memory(BaseModel):
    """
    Everything stored in the settings memory of a board.
    """

    board: BoardSettings | None = None
    """
    Board settings, None if the board is not set up.
    """

    display: DisplaySettings | None = None
    """
    Display settings, None if they were never saved.
    """
