# RemoteLedMatrix Setup Script

Setup script of RemoteLedMatrix, a service for programming small LED displays remotely. It is a command line tool which turns an ordinary ESP32 with LED matrices, connected to a computer over USB, into a board controlled from the web client.

---

## Table of Contents

- [Overview](#overview)
- [Features](#features)
- [Connections](#connections)
- [Tech Stack](#tech-stack)
- [Project Structure](#project-structure)
- [Getting Started](#getting-started)
- [Commands](#commands)
- [Setup Flow](#setup-flow)
- [Design Decisions](#design-decisions)

---

## Overview

The script is needed when a board is set up for the first time, and later to change its settings. It is responsible for:

- installing the firmware;
- registering the board in the account of the user;
- saving the credentials, Wi-Fi and display settings to the board;
- deleting the board from the account.

It runs on the computer of the user. After the setup the board works on its own, and neither the script nor the USB connection is needed.

---

## Features

### Setup

- The whole setup is a single command which asks for everything it needs.
- The firmware is downloaded ready-made, nothing has to be compiled.
- The setup is finished only when the board has really connected to the server. If it has not, the board is deleted from the account, and the user can enter the Wi-Fi credentials again.
- A board which is already set up can be set up again, also for another account or server.

### Display

- Supports from 1 to 32 matrices in a row and from 1 to 32 rows.
- The rotation of matrices, the order of the chain, brightness and pins can be changed.

### Maintenance

- Changes Wi-Fi or display settings without a new registration.
- Updates the firmware and keeps all settings.

### Checks

- Finds the board among serial ports, and asks the user if there are several.
- Checks the chip and the size of its flash memory, the firmware file and all entered values.
- Refuses to save `localhost` as a server address, because for the board it would mean the board itself.

---

## Connections

| Service | Direction | Purpose |
|---|---|---|
| **Board** (`board-firmware`) | Script →, USB | Installs the firmware, reads and writes the settings |
| **API** (`backend`) | Script →, HTTPS | Logs in, creates and deletes the board, waits for its first connection |
| **GitHub Releases** | Script →, HTTPS | Downloads the latest `firmware.bin` |

The account has to be created in the web client (`frontend`) in advance. The script and the firmware share no code, only the format of the settings partition, so its address, size and keys must be the same in both.

---

## Tech Stack

| Technology | Role |
|---|---|
| **Python 3.14** | Runtime |
| **esptool** | Reads and writes the flash memory of the board |
| **esp-idf-nvs-partition-gen** | Creates the settings partition |
| **pyserial** | Finds the board among serial ports |
| **httpx** | Requests to the API and GitHub |
| **Pydantic 2** | Settings and their validation |

---

## Project Structure

```
setup-script/
├── main.py             # Command line interface
├── config.py           # Settings from .env
├── src/
│   ├── commands.py     # Logic of all commands
│   ├── prompts.py      # Questions to the user
│   ├── device.py       # Access to the board over USB
│   ├── firmware.py     # Downloading and checking the firmware
│   ├── nvs.py          # Format of the settings partition
│   ├── models.py       # Settings stored on the board
│   ├── api.py          # API client
│   └── errors.py       # Errors shown to the user
└── tests/
```

---

## Getting Started

### Requirements

- Python 3.14+ and [uv](https://docs.astral.sh/uv/)
- An ordinary ESP32 (not S2, S3 or C3) with at least 4 MB of flash memory and MAX7219 matrices
- A USB cable which supports data, and a driver for the board's USB chip (CP210x or CH340)
- A RemoteLedMatrix account

### Installation

```bash
uv sync
```

### Configuration

Create `.env` next to the script, see `.env.example`:

| Variable | Required | Description |
|---|---|---|
| `API_URL` | Yes | API address without `/api/v1` |
| `MQTT_URI` | Yes | Broker address: `mqtts://<host>:443` for AWS IoT Core, `mqtt://<host>:1883` for Mosquitto |
| `MQTT_AUTHORIZER` | IoT Core only | Name of the custom authorizer |
| `FIRMWARE_REPOSITORY` | Unless `--firmware` is used | GitHub repository with the firmware, `owner/name` |
| `CONNECTION_TIMEOUT` | No | Seconds to wait for a new board to connect, 90 by default |

The first three values are also saved to the board, so the addresses must be reachable from its network.

### Launch

```bash
uv run python main.py setup
```

### Tests

```bash
uv run pytest
```

Neither a board nor a server is needed.

---

## Commands

| Command | Description |
|---|---|
| `setup` | Set up a board. If it is already set up, unregister it first after a confirmation |
| `reset-wifi` | Change the Wi-Fi network and password |
| `reset-display` | Change the number and arrangement of matrices, brightness and pins |
| `reflash` | Update the firmware and keep all settings |
| `unregister` | Delete the board from the account and erase its settings |

| Option | Commands | Description |
|---|---|---|
| `--port COM3` | All | Serial port, if it is not found automatically |
| `--firmware <file>` | `setup`, `reflash` | Local firmware file instead of the latest release |

---

## Setup Flow

```mermaid
flowchart TD
    A["Read the board's settings"] --> B{Already set up?}
    B -->|"Yes, confirmed"| C["Get the firmware, log in, unregister"]
    B -->|"No"| D["Get the firmware, log in"]
    C --> E["Ask for the name and display"]
    D --> E
    E --> F["Install the firmware"]
    F --> G["Ask for Wi-Fi"]
    G --> H["Register the board, save its settings"]
    H --> I{Connected?}
    I -->|"Yes"| J["Done"]
    I -->|"No"| K["Delete it from the account"]
    K -->|"Try again"| G
```

---

## Design Decisions

- **The firmware is the same for all boards.** Everything specific is in a separate settings partition, so users do not need a compiler, and an update does not affect the settings.
- **A board always has an owner.** The script requires a login, so there are no boards which belong to nobody.
- **The board token is saved only to the board.** It is not shown to the user or written to files on the computer. If it is lost, the board is simply set up again.
- **Success means a real connection.** The script waits until the API sees a request from the board, which checks Wi-Fi, the server address and the credentials at once.
- **Failed setups are cleaned up.** If the setup fails or is interrupted after the registration, the script deletes the board from the account.
- **Display settings are kept after the deletion.** The firmware needs them to turn off the matrices, which keep the last image while they have power.
