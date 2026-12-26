from contextlib import contextmanager
from typing import Any, Final, Iterator

import esptool
from esptool.logger import log
from esptool.util import flash_size_bytes
from serial import SerialException
from serial.tools.list_ports import comports

from src import nvs
from src.errors import SetupError
from src.models import Memory

_BAUD_RATE: Final[int] = 460800
_MIN_FLASH_SIZE: Final[int] = 4 * 1024 * 1024


class Device:
    """
    Board connected over USB.

    Every operation connects to the board separately and restarts it at the end.
    """

    def __init__(
            self,
            port: str,
    ) -> None:
        """
        Initialize the device.

        :param port: Serial port.
        """

        self._port: str = port

    def read_memory(self) -> Memory:
        """
        Read the settings from the board.

        :return: Stored settings, empty if the board is new.
        :raises SetupError: If the board is unavailable.
        """

        with self._connect() as esp:
            return nvs.decode(esptool.read_flash(esp, nvs.NVS_OFFSET, nvs.NVS_SIZE, no_progress=True))

    def write_memory(self, memory: Memory) -> None:
        """
        Replace the settings of the board.

        :param memory: Settings to store.
        :raises SetupError: If the board is unavailable.
        """

        with self._connect() as esp:
            esptool.write_flash(esp, [(nvs.NVS_OFFSET, nvs.encode(memory))], no_progress=True)

    def write_firmware(self, firmware: bytes) -> None:
        """
        Replace the firmware of the board, the settings are kept.

        :param firmware: Merged firmware image.
        :raises SetupError: If the board is unavailable.
        """

        with self._connect() as esp:
            esptool.write_flash(esp, [(0, firmware)])

    @contextmanager
    def _connect(self) -> Iterator[Any]:
        """
        Connect to the bootloader of the board, and restart the board afterward.

        :return: Context manager with an esptool loader.
        :raises SetupError: If the board is unavailable or has an unsupported chip.
        """

        log.set_verbosity("compact")

        try:
            with esptool.detect_chip(self._port) as loader:
                if loader.CHIP_NAME != "ESP32":
                    raise SetupError(f"The firmware supports only ESP32, but the board has {loader.CHIP_NAME}")

                esp: Any = esptool.run_stub(loader)

                if esp.IS_STUB:
                    esp.change_baud(_BAUD_RATE)

                esptool.attach_flash(esp)
                _check_flash_size(esp)

                yield esp

                esptool.reset_chip(esp, "hard-reset")
        except (esptool.FatalError, SerialException, OSError) as error:
            raise SetupError(
                f"Cannot access the board on {self._port}: {error}\n"
                "Close other programs which use the port, and try holding the BOOT button while connecting",
            ) from error


def find_ports() -> list[tuple[str, str]]:
    """
    Find serial ports of USB devices.

    :return: Port names and descriptions.
    """

    return [(port.device, port.description) for port in comports() if port.vid is not None]


def _check_flash_size(esp: Any) -> None:
    """
    Check that the partitions of the firmware fit into the flash memory.

    :param esp: Connected esptool loader.
    :raises SetupError: If the memory is too small.
    """

    size: str | None = esptool.detect_flash_size(esp)

    if size is not None and flash_size_bytes(size) < _MIN_FLASH_SIZE:
        raise SetupError(f"The board has only {size} of flash memory, at least 4MB is required")
