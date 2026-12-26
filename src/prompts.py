from getpass import getpass
from typing import Any, Final

from pydantic import ValidationError

from src.models import DisplaySettings, WifiSettings

BOARD_NAME_MAX_LENGTH: Final[int] = 64


def confirm(question: str, *, default: bool = False) -> bool:
    """
    Ask a yes/no question.

    :param question: Question text.
    :param default: Result if the answer is empty.
    :return: True if the user agreed, False otherwise.
    """

    while True:
        answer: str = input(f"{question} [{'Y/n' if default else 'y/N'}]: ").strip().lower()

        if not answer:
            return default

        if answer in ("y", "yes", "n", "no"):
            return answer.startswith("y")


def choose_port(ports: list[tuple[str, str]]) -> str:
    """
    Ask which port the board is connected to.

    :param ports: Port names and descriptions.
    :return: Port name.
    """

    for number, (port, description) in enumerate(ports, start=1):
        print(f"  {number}. {port}: {description}")

    while True:
        answer: str = input("Number of the board's port: ").strip()

        if answer.isdecimal() and 1 <= int(answer) <= len(ports):
            return ports[int(answer) - 1][0]


def ask_credentials() -> tuple[str, str]:
    """
    Ask for user credentials.

    :return: Email and password.
    """

    return input("Email: ").strip(), getpass("Password: ")


def ask_board_name() -> str | None:
    """
    Ask for a display name of the board.

    :return: Name, None if it is empty.
    """

    while True:
        name: str = input("Board name (optional): ").strip()

        if len(name) <= BOARD_NAME_MAX_LENGTH:
            return name or None

        print(f"  The name must not be longer than {BOARD_NAME_MAX_LENGTH} characters")


def ask_wifi() -> WifiSettings:
    """
    Ask for Wi-Fi credentials.

    :return: Valid credentials.
    """

    print("\nWi-Fi (ESP32 supports only 2.4 GHz networks)")

    while True:
        try:
            return WifiSettings(
                wifi_ssid=input("Network name: "),
                wifi_password=getpass("Network password (empty for an open network): "),
            )
        except ValidationError as error:
            _print_errors(error)


def ask_display(current: DisplaySettings | None) -> DisplaySettings:
    """
    Ask for display settings.

    :param current: Current settings which are offered by default.
    :return: Valid settings.
    """

    display: DisplaySettings = current if current is not None else DisplaySettings()

    while True:
        print(
            f"\nDisplay: {display.columns * 8}x{display.rows * 8} pixels"
            f" ({display.columns} modules in a row, {display.rows} in a column)\n"
            f"  chain starts on the {'left' if display.from_left else 'right'}"
            f"{', turns back in every other row' if display.serpentine else ''}"
            f", modules are turned by {display.rotation * 90} degrees\n"
            f"  brightness {display.brightness}"
            f", pins: DIN {display.pin_din}, CLK {display.pin_clk}, CS {display.pin_cs}",
        )

        if confirm("Is it correct?", default=True):
            return display

        values: dict[str, Any] = {
            "columns": _ask_number("Modules in a row", display.columns),
            "rows": _ask_number("Modules in a column", display.rows),
            "from_left": confirm(
                "Is the first module of the chain (connected to the board) on the left?",
                default=display.from_left,
            ),
            "rotation": _ask_number("Clockwise turn of the modules, in quarters (0-3)", display.rotation),
            "brightness": _ask_number("Brightness (0-15)", display.brightness),
            "pin_din": _ask_number("DIN pin", display.pin_din),
            "pin_clk": _ask_number("CLK pin", display.pin_clk),
            "pin_cs": _ask_number("CS pin", display.pin_cs),
        }
        values["serpentine"] = values["rows"] > 1 and confirm(
            "Does the chain turn back in every other row?",
            default=display.serpentine,
        )

        try:
            display = DisplaySettings.model_validate(values)
        except ValidationError as error:
            _print_errors(error)


def _ask_number(question: str, default: int) -> int:
    """
    Ask for a non-negative number.

    :param question: Question text.
    :param default: Result if the answer is empty.
    :return: Number.
    """

    while True:
        answer: str = input(f"{question} [{default}]: ").strip()

        if not answer:
            return default

        if answer.isdecimal():
            return int(answer)


def _print_errors(error: ValidationError) -> None:
    """
    Print validation errors without the entered values, as they may contain a password.

    :param error: Validation error.
    """

    for issue in error.errors():
        field: str = f"{issue['loc'][0]}: " if issue["loc"] else ""
        print(f"  {field}{issue['msg'].removeprefix('Value error, ')}")
