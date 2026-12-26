from pathlib import Path
from typing import Final

import httpx

from src.errors import SetupError
from src.nvs import NVS_OFFSET

FIRMWARE_NAME: Final[str] = "firmware.bin"
"""
Name of the release file. It contains a bootloader, a partition table and an application, and is written from address 0.
"""

_BOOTLOADER_OFFSET: Final[int] = 0x1000
_IMAGE_MAGIC: Final[int] = 0xE9


def load_firmware(path: Path | None, repository: str | None) -> bytes:
    """
    Read the firmware from a file, or download it from the latest GitHub release.

    :param path: Path to a file, has priority over the repository.
    :param repository: GitHub repository in the format of owner/name.
    :return: Merged firmware image.
    :raises SetupError: If the firmware is unavailable or invalid.
    """

    if path is not None:
        try:
            firmware: bytes = path.read_bytes()
        except OSError as error:
            raise SetupError(f"Cannot read the firmware: {error}") from error
    elif repository is not None:
        firmware = _download(repository)
    else:
        raise SetupError("Set FIRMWARE_REPOSITORY in .env, or pass a file with --firmware")

    if len(firmware) <= _BOOTLOADER_OFFSET or firmware[_BOOTLOADER_OFFSET] != _IMAGE_MAGIC:
        raise SetupError("The file is not a merged ESP32 firmware image")

    if len(firmware) > NVS_OFFSET:
        raise SetupError("The firmware is too large and would overwrite the settings of the board")

    return firmware


def _download(repository: str) -> bytes:
    """
    Download the firmware from the latest release.

    :param repository: GitHub repository in the format of owner/name.
    :return: File content.
    :raises SetupError: If the download failed.
    """

    url: str = f"https://github.com/{repository}/releases/latest/download/{FIRMWARE_NAME}"
    print("Downloading the firmware...")

    try:
        return httpx.get(url, follow_redirects=True, timeout=60).raise_for_status().content
    except httpx.HTTPError as error:
        raise SetupError(f"Cannot download the firmware: {error}") from error
