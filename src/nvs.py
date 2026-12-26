from io import BytesIO
from struct import unpack_from
from typing import Any, Final, Iterator
from zlib import crc32

from esp_idf_nvs_partition_gen import nvs_partition_gen
from pydantic import ValidationError

from src.models import BoardSettings, DisplaySettings, Memory

NVS_OFFSET: Final[int] = 0x210000
"""
Address of the settings partition, must match partitions.csv of the firmware.
"""

NVS_SIZE: Final[int] = 0x6000
"""
Size of the settings partition, must match partitions.csv of the firmware.
"""

_NAMESPACE: Final[str] = "board"

_PAGE_SIZE: Final[int] = 4096
_ENTRY_SIZE: Final[int] = 32
_ENTRIES_OFFSET: Final[int] = 64
_ENTRY_COUNT: Final[int] = 126

_USED_PAGE_STATES: Final[frozenset[int]] = frozenset({0xFFFFFFFE, 0xFFFFFFFC, 0xFFFFFFF8})
_WRITTEN_ENTRY: Final[int] = 0b10

_TYPE_U8: Final[int] = 0x01
_TYPE_STRING: Final[int] = 0x21


def encode(memory: Memory) -> bytes:
    """
    Create an image of the settings partition.

    :param memory: Settings to store.
    :return: Image which occupies the whole partition.
    """

    output: BytesIO = BytesIO()

    nvs: Any = nvs_partition_gen.nvs_open(output, NVS_SIZE - _PAGE_SIZE, version=nvs_partition_gen.Page.VERSION2)
    nvs.write_namespace(_NAMESPACE)

    for model in (memory.display, memory.board):
        if model is None:
            continue

        for key, value in model.model_dump().items():
            if isinstance(value, str):
                nvs.write_entry(key, value, "string")
            else:
                nvs.write_entry(key, int(value), "u8")

    nvs_partition_gen.nvs_close(nvs)
    return output.getvalue()


def decode(image: bytes) -> Memory:
    """
    Read settings from an image of the settings partition.

    Damaged and unknown data is ignored, so the memory of a board with another firmware is just empty.

    :param image: Image of the partition.
    :return: Stored settings.
    """

    entries: list[tuple[int, str, int | str]] = [
        entry
        for offset in range(0, len(image), _PAGE_SIZE)
        for entry in _read_page(image[offset:offset + _PAGE_SIZE])
    ]

    namespace: int | str | None = next(
        (value for index, key, value in entries if index == 0 and key == _NAMESPACE),
        None,
    )
    values: dict[str, int | str] = {key: value for index, key, value in entries if index == namespace}

    return Memory(
        board=_validate(BoardSettings, values),
        display=_validate(DisplaySettings, values),
    )


def _validate[T: (BoardSettings, DisplaySettings)](model: type[T], values: dict[str, int | str]) -> T | None:
    """
    Create a model only if all of its values are stored.

    :param model: Model class.
    :param values: Stored values.
    :return: Model instance, None if the values are incomplete or invalid.
    """

    if not model.model_fields.keys() <= values.keys():
        return None

    try:
        return model.model_validate(values)
    except ValidationError:
        return None


def _read_page(page: bytes) -> Iterator[tuple[int, str, int | str]]:
    """
    Read numbers and strings from a page.

    :param page: Page content.
    :return: Iterator over namespace indexes, keys and values.
    """

    if len(page) < _PAGE_SIZE or unpack_from("<I", page)[0] not in _USED_PAGE_STATES:
        return

    index: int = 0

    while index < _ENTRY_COUNT:
        state: int = page[_ENTRY_SIZE + index // 4] >> (index % 4 * 2) & 0b11
        offset: int = _ENTRIES_OFFSET + index * _ENTRY_SIZE
        entry: bytes = page[offset:offset + _ENTRY_SIZE]

        if state != _WRITTEN_ENTRY or unpack_from("<I", entry, 4)[0] != _crc(entry[:4] + entry[8:]):
            index += 1
            continue

        namespace, entry_type, span = entry[0], entry[1], entry[2]
        key: str = entry[8:24].split(b"\0", 1)[0].decode(errors="replace")

        if entry_type == _TYPE_U8:
            yield namespace, key, entry[24]
        elif entry_type == _TYPE_STRING:
            size, checksum = unpack_from("<H2xI", entry, 24)
            data: bytes = page[offset + _ENTRY_SIZE:offset + _ENTRY_SIZE + size]

            if _crc(data) == checksum:
                yield namespace, key, data.rstrip(b"\0").decode(errors="replace")

        index += max(span, 1)


def _crc(data: bytes) -> int:
    """
    Calculate a checksum the way NVS does.

    :param data: Data to check.
    :return: Checksum.
    """

    return crc32(data, 0xFFFFFFFF)
