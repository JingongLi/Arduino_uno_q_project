# Arduino UNO Q + DFRobot DFR0997 IPS LCD

Port of the third-party **DFRobot_LcdDisplay** library (SKU: `DFR0997`, 2.0" 320×240 IPS serial/I²C display) to the **Arduino UNO Q** (`arduino:zephyr:unoq`, STM32U585 Cortex-M33 MCU + Qualcomm Dragonwing Debian Linux MPU), along with a hybrid **Python ↔ STM32** dashboard using `Arduino_RouterBridge` and a headless SSH deployment script.

## Repository Contents

- `DFRobot_LcdDisplay/` — Patched third-party library and examples for Arduino UNO Q (Zephyr OS) while preserving compatibility with classic Arduino boards (MIT License, see `DFRobot_LcdDisplay/LICENCE`).
- `lcd-python-dashboard/` — Hybrid Arduino UNO Q App (`app.yaml`, `sketch/sketch.ino`, `python/main.py`) that exposes `DFRobot_LcdDisplay` drawing primitives over `Arduino_RouterBridge` (`Bridge.provide_safe`) and renders a live Linux system monitor (CPU, RAM, SoC temperature, load average, uptime, and clock) from Python.
- `deploy.sh` — One-command headless deployment script over SSH using `arduino-app-cli` (no Arduino App Lab GUI required).

## Key UNO Q Portability Fixes in `DFRobot_LcdDisplay`

- **`src/DFRobot_LcdDisplay.h`:**
  - Replaced `#include <String.h>` with `<string.h>` and `<stdlib.h>` (fixes case-sensitive compile failure on Linux / Arduino App Lab).
  - Made `ENABLE_DBG` / `DBG(...)` opt-in instead of unconditionally calling `Serial.print(...)`.
  - Widened `color` parameters from `uint16_t` to `uint32_t` in slider and time/date helpers for 24-bit RGB888 colors.
- **`src/DFRobot_LcdDisplay.cpp`:**
  - Fixed `DFRobot_Lcd_IIC::begin()` NULL check order and duplicate `_pWire->begin()` call.
  - Added `NULL` pointer guards in `writeCommand` / `readACK` and fixed a linked-list head-clearing bug in `deleteNodeByID()`.
- **`examples/station/station.ino`:**
  - Replaced AVR-only `<MsTimer2.h>` with a portable `millis()` 1-second tick.

## Wiring (Arduino UNO Q ↔ DFR0997)

Unlike a classic Arduino UNO R3, **`A4`/`A5` are not wired to `Wire` on the Arduino UNO Q**.

### I²C Mode (Recommended — DFR0997 DIP switch set to `I2C`)

| DFR0997 Gravity Pin | Arduino UNO Q Pin (`&Wire`, default) | Alternative (`&Wire1`) |
| :--- | :--- | :--- |
| `+` | `5V` (recommended) or `3.3V` | Qwiic `3.3V` |
| `-` | `GND` | Qwiic `GND` |
| `C` (SCL) | `SCL` (**D21**, next to `AREF`) | Qwiic `SCL` |
| `D` (SDA) | `SDA` (**D20**, next to `AREF`) | Qwiic `SDA` |

*(Unplug the display's own USB-C cable from any computer while using I²C, as USB mass-storage mode locks out I²C.)*

### UART Mode (DFR0997 DIP switch set to `UART`)

Comment out `#define I2C_COMMUNICATION` in the sketch; examples automatically select `Serial1`:
- Display `T` (TX) → UNO Q **D0 (RX)**
- Display `R` (RX) → UNO Q **D1 (TX)**

## Quickstart (Headless SSH Deployment)

Set `UNOQ_HOST` to your board's SSH address (default in `deploy.sh` can be overridden via environment variable):

```bash
# Deploy and run the hybrid Python + LCD system monitor
UNOQ_HOST=arduino@<board-ip> ./deploy.sh lcd-python-dashboard

# Deploy any standalone C++ example
UNOQ_HOST=arduino@<board-ip> ./deploy.sh station lcd-cli-demo
UNOQ_HOST=arduino@<board-ip> ./deploy.sh background lcd-cli-demo

# Manage running apps on the board
UNOQ_HOST=arduino@<board-ip> ./deploy.sh ps
UNOQ_HOST=arduino@<board-ip> ./deploy.sh logs lcd-python-dashboard
UNOQ_HOST=arduino@<board-ip> ./deploy.sh stop lcd-python-dashboard
```

To auto-start the dashboard when the UNO Q boots:
```bash
ssh arduino@<board-ip> "arduino-app-cli properties set default user:lcd-python-dashboard"
```
