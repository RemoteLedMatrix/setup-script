import sys
from argparse import ArgumentParser, Namespace
from pathlib import Path

from pydantic import ValidationError

from config import Config
from src import commands, prompts
from src.device import Device, find_ports
from src.errors import SetupError


def main() -> int:
    """
    Run the command line interface.

    :return: Exit code.
    """

    arguments: Namespace = _parse_arguments()

    try:
        _run(arguments)
    except SetupError as error:
        print(f"\nError: {error}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nInterrupted", file=sys.stderr)
        return 130

    return 0


def _parse_arguments() -> Namespace:
    """
    Parse command line arguments.

    :return: Parsed arguments.
    """

    common: ArgumentParser = ArgumentParser(add_help=False)
    common.add_argument("--port", help="serial port of the board, found automatically by default")

    firmware: ArgumentParser = ArgumentParser(add_help=False)
    firmware.add_argument("--firmware", type=Path, help="local firmware file instead of the latest GitHub release")

    parser: ArgumentParser = ArgumentParser(description="Set up RemoteLedMatrix boards over USB.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("setup", parents=[common, firmware], help="set up a board, or set it up again")
    subparsers.add_parser("reset-wifi", parents=[common], help="change Wi-Fi credentials")
    subparsers.add_parser("reset-display", parents=[common], help="change the size and connection of the display")
    subparsers.add_parser("reflash", parents=[common, firmware], help="update the firmware, keep the settings")
    subparsers.add_parser("unregister", parents=[common], help="delete the board from the account and erase it")

    return parser.parse_args()


def _run(arguments: Namespace) -> None:
    """
    Run the chosen command.

    :param arguments: Command line arguments.
    :raises SetupError: If the command failed.
    """

    match arguments.command:
        case "setup":
            config: Config = _load_config()
            commands.setup(_find_device(arguments.port), config, arguments.firmware)
        case "reflash":
            config = _load_config()
            commands.reflash(_find_device(arguments.port), config, arguments.firmware)
        case "reset-wifi":
            commands.reset_wifi(_find_device(arguments.port))
        case "reset-display":
            commands.reset_display(_find_device(arguments.port))
        case "unregister":
            commands.unregister(_find_device(arguments.port))


def _load_config() -> Config:
    """
    Load the config.

    :return: Config instance.
    :raises SetupError: If it is invalid.
    """

    try:
        return Config()
    except ValidationError as error:
        problems: str = "\n".join(f"  {str(issue['loc'][0]).upper()}: {issue['msg']}" for issue in error.errors())
        raise SetupError(f"Check the .env file, see .env.example\n{problems}") from error


def _find_device(port: str | None) -> Device:
    """
    Find the connected board, and ask the user if there are several candidates.

    :param port: Serial port, None to find it automatically.
    :return: Device instance.
    :raises SetupError: If there are no suitable ports.
    """

    if port is not None:
        return Device(port)

    ports: list[tuple[str, str]] = find_ports()

    if not ports:
        raise SetupError(
            "No board is found. Check that the USB cable supports data, and install the driver of the board's "
            "USB chip (CP210x or CH340). You can also set the port with --port",
        )

    if len(ports) == 1:
        print(f"Using {ports[0][0]}: {ports[0][1]}")
        return Device(ports[0][0])

    return Device(prompts.choose_port(ports))


if __name__ == "__main__":
    sys.exit(main())
