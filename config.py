from pathlib import Path
from typing import Annotated

from pydantic import AfterValidator, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    """
    Script settings, read from environment variables and the .env file next to the script.
    """

    model_config = SettingsConfigDict(
        env_file=Path(__file__).parent / ".env",
        extra="ignore",
    )

    api_url: Annotated[str, AfterValidator(lambda value: value.rstrip("/"))] = Field(pattern=r"^https?://")
    """
    Backend address without /api/v1. It is also saved to the board, so it must be reachable from the board's network.
    """

    mqtt_uri: str = Field(pattern=r"^mqtts?://")
    """
    MQTT broker address for the board: mqtts://host:443 for IoT Core, mqtt://host:1883 for Mosquitto.
    """

    mqtt_authorizer: str = ""
    """
    Name of the IoT Core custom authorizer, empty for Mosquitto.
    """

    firmware_repository: str | None = Field(default=None, pattern=r"^[\w.-]+/[\w.-]+$")
    """
    GitHub repository in the format of owner/name, whose latest release contains the firmware.
    """

    connection_timeout: int = Field(default=90, gt=0)
    """
    Time in seconds to wait for the first connection of a new board.
    """
