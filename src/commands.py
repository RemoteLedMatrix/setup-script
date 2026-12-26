from http import HTTPStatus
from ipaddress import ip_address
from pathlib import Path
from time import monotonic, sleep
from typing import Final
from urllib.parse import urlsplit

from config import Config
from src import prompts
from src.api import APIClient
from src.device import Device
from src.errors import APIError, SetupError
from src.firmware import load_firmware
from src.models import BoardSettings, DisplaySettings, Memory, WifiSettings

_LOGIN_ATTEMPTS: Final[int] = 3
_POLL_INTERVAL: Final[float] = 2.5


def setup(device: Device, config: Config, firmware_path: Path | None) -> None:
    """
    Set up a board: register it, install the firmware and wait until the board connects.

    A board which is already set up is unregistered first, if the user agrees.

    :param device: Connected board.
    :param config: Config instance.
    :param firmware_path: Path to a firmware file, None to download it.
    :raises SetupError: If the setup failed.
    """

    for url in (config.api_url, config.mqtt_uri):
        _check_reachable_from_board(url)

    memory: Memory = device.read_memory()

    if memory.board is not None:
        print(f"\nThis board is already set up, its ID is {memory.board.board_id}.")
        print("If you continue, it will be deleted from the account together with its pattern, and registered again.")

        if not prompts.confirm("Continue?"):
            return

    firmware: bytes = load_firmware(firmware_path, config.firmware_repository)

    with _login(config.api_url) as api:
        if memory.board is not None:
            if memory.board.api_url == config.api_url:
                _unregister(device, memory, api)
            else:
                with _login(memory.board.api_url) as previous_api:
                    _unregister(device, memory, previous_api)

        name: str | None = prompts.ask_board_name()
        display: DisplaySettings = prompts.ask_display(memory.display)

        print("\nInstalling the firmware...")
        device.write_firmware(firmware)

        while True:
            wifi: WifiSettings = prompts.ask_wifi()

            if _register(device, api, config, name=name, display=display, wifi=wifi):
                print("\nThe board is connected and ready.")
                return

            print("\nThe board has not connected, so it is deleted from the account.")
            print("Check the Wi-Fi name and password, and that the network has access to the server.")

            if not prompts.confirm("Try again?", default=True):
                raise SetupError("The board is not set up")


def reset_wifi(device: Device) -> None:
    """
    Change Wi-Fi credentials of a board.

    :param device: Connected board.
    :raises SetupError: If the board is not set up or unavailable.
    """

    memory: Memory = device.read_memory()

    if memory.board is None:
        raise SetupError("The board is not set up, run the setup command")

    board: BoardSettings = memory.board.model_copy(update=prompts.ask_wifi().model_dump())
    device.write_memory(Memory(board=board, display=memory.display))

    print("\nWi-Fi settings are saved, the board is restarting.")


def reset_display(device: Device) -> None:
    """
    Change display settings of a board, for example after adding more modules.

    :param device: Connected board.
    :raises SetupError: If the board is not set up or unavailable.
    """

    memory: Memory = device.read_memory()

    if memory.board is None:
        raise SetupError("The board is not set up, run the setup command")

    device.write_memory(Memory(board=memory.board, display=prompts.ask_display(memory.display)))

    print("\nDisplay settings are saved, the board is restarting.")


def reflash(device: Device, config: Config, firmware_path: Path | None) -> None:
    """
    Update the firmware of a board and keep its settings.

    :param device: Connected board.
    :param config: Config instance.
    :param firmware_path: Path to a firmware file, None to download it.
    :raises SetupError: If the firmware or the board is unavailable.
    """

    device.write_firmware(load_firmware(firmware_path, config.firmware_repository))

    print("\nThe firmware is updated, the board is restarting.")


def unregister(device: Device) -> None:
    """
    Delete a board from the account and erase its settings.

    :param device: Connected board.
    :raises SetupError: If the board is not set up or unavailable, or the user refused.
    """

    memory: Memory = device.read_memory()

    if memory.board is None:
        raise SetupError("The board is not set up")

    print(f"\nThe board {memory.board.board_id} will be deleted from the account together with its pattern.")

    if not prompts.confirm("Continue?"):
        return

    with _login(memory.board.api_url) as api:
        _unregister(device, memory, api)

    print("\nThe board is deleted, its settings are erased.")


def _unregister(device: Device, memory: Memory, api: APIClient) -> None:
    """
    Delete a board from the server, and erase its settings.

    :param device: Connected board.
    :param memory: Current settings of the board, which must be set up.
    :param api: Client of the server where the board is registered.
    :raises SetupError: If it failed, or the user refused.
    """

    if memory.board is not None and not api.delete_board(memory.board.board_id):
        print("\nThere is no such board in this account: it is already deleted, or belongs to another user.")

        if not prompts.confirm("Erase its settings anyway?"):
            raise SetupError("The board is not changed")

    device.write_memory(Memory(display=memory.display))


def _register(
        device: Device,
        api: APIClient,
        config: Config,
        *,
        name: str | None,
        display: DisplaySettings,
        wifi: WifiSettings,
) -> bool:
    """
    Create a board on the server, save its settings and wait until it connects.

    If anything goes wrong, the created board is deleted.

    :param device: Connected board.
    :param api: Client of the logged-in user.
    :param config: Config instance.
    :param name: Display name of the board.
    :param display: Display settings.
    :param wifi: Wi-Fi credentials.
    :return: True if the board has connected, False otherwise.
    :raises SetupError: If the server or the board is unavailable.
    """

    board_id, token = api.create_board(name)
    connected: bool = False

    try:
        device.write_memory(Memory(
            board=BoardSettings(
                **wifi.model_dump(),
                board_id=board_id,
                token=token,
                api_url=config.api_url,
                mqtt_uri=config.mqtt_uri,
                mqtt_authorizer=config.mqtt_authorizer,
            ),
            display=display,
        ))

        print(f"\nWaiting for the board to connect, up to {config.connection_timeout} seconds...")
        connected = _wait_for_connection(api, board_id, config.connection_timeout)
    finally:
        if not connected:
            _discard(device, api, board_id, display)

    return connected


def _discard(device: Device, api: APIClient, board_id: str, display: DisplaySettings) -> None:
    """
    Delete a board which could not be set up. Errors are only printed, so that they do not hide the original one.

    :param device: Connected board.
    :param api: Client of the logged-in user.
    :param board_id: Board ID.
    :param display: Display settings to keep on the board.
    """

    try:
        api.delete_board(board_id)
    except SetupError as error:
        print(f"Failed to delete the board {board_id} from the account, delete it manually: {error}")

    try:
        device.write_memory(Memory(display=display))
    except SetupError as error:
        print(f"Failed to erase the settings of the board: {error}")


def _wait_for_connection(api: APIClient, board_id: str, timeout: float) -> bool:
    """
    Wait for the first request of a board to the server.

    :param api: Client of the logged-in user.
    :param board_id: Board ID.
    :param timeout: Maximum time in seconds.
    :return: True if the board has connected, False otherwise.
    :raises APIError: If the server rejected a request.
    """

    deadline: float = monotonic() + timeout

    while monotonic() < deadline:
        sleep(_POLL_INTERVAL)

        try:
            if api.was_seen(board_id):
                return True
        except APIError as error:
            if not error.is_temporary:
                raise

    return False


def _login(api_url: str) -> APIClient:
    """
    Ask for credentials and log in.

    :param api_url: Backend address without /api/v1.
    :return: Client of the logged-in user.
    :raises APIError: If the server is unavailable, or the credentials are wrong several times in a row.
    """

    print(f"\nLog in to {api_url}")

    api: APIClient = APIClient(api_url)
    attempt: int = 1

    while True:
        try:
            api.login(*prompts.ask_credentials())
            return api
        except APIError as error:
            wrong_input: bool = error.status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.UNPROCESSABLE_CONTENT)

            if not wrong_input or attempt == _LOGIN_ATTEMPTS:
                raise

            print(f"  {error}")
            attempt += 1


def _check_reachable_from_board(url: str) -> None:
    """
    Check that an address is not local: for the board it would mean the board itself.

    :param url: Address which is saved to the board.
    :raises SetupError: If the address is local.
    """

    host: str = urlsplit(url).hostname or ""

    try:
        is_local: bool = ip_address(host).is_loopback
    except ValueError:
        is_local = host == "localhost"

    if is_local:
        raise SetupError(f"The board cannot use {url}: replace {host} with the address of this computer in the network")
