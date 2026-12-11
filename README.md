# Arduino UNO Q + DFRobot DFR0997 IPS LCD

Port of the third-party **DFRobot_LcdDisplay** library (SKU: `DFR0997`, 2.0" 320×240 IPS serial/I²C display) to the **Arduino UNO Q** (`arduino:zephyr:unoq`, STM32U585 Cortex-M33 MCU + Qualcomm Dragonwing Debian Linux MPU), along with a hybrid **Python ↔ STM32** dashboard using `Arduino_RouterBridge` and a headless SSH deployment script.

## Repository Contents

- `DFRobot_LcdDisplay/` — Patched third-party library and examples for Arduino UNO Q (Zephyr OS) while preserving compatibility with classic Arduino boards (MIT License, see `DFRobot_LcdDisplay/LICENCE`).
- `lcd-python-dashboard/` — Hybrid Arduino UNO Q App (`app.yaml`, `sketch/sketch.ino`, `python/main.py`) that exposes `DFRobot_LcdDisplay` drawing primitives over `Arduino_RouterBridge` (`Bridge.provide_safe`) and renders a live Linux system monitor (CPU, RAM, SoC temperature, load average, uptime, and local clock) from Python.
- `usb-camera-stream/` — Live MJPEG web camera server (FastAPI + OpenCV V4L2 on port `8080`) for the DFR1154 ESP32-S3 USB UVC camera (`/dev/video2`) with live resolution switching (`320×240`, `640×480`, `1280×720`) and snapshot download.
- `ai-vision-lcd/` — Full-stack Edge AI UNO Q App combining the DFR1154 USB UVC camera, Arduino `video_object_detection` (Edge Impulse), Web UI (port `7000`), and live DFR0997 IPS LCD HUD via `Arduino_RouterBridge`.
- `USBWebCamera/` — Prebuilt ESP32-S3 OV3660 UVC webcam firmware binaries (`0x0.bin`, `0x8000.bin`, `0x10000.bin`) for the DFRobot DFR1154.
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

To auto-start an app when the UNO Q boots:
```bash
ssh arduino@<board-ip> "arduino-app-cli properties set default user:lcd-python-dashboard"
```

## DFR1154 ESP32-S3 USB Camera Setup

1. **Flash UVC webcam firmware** onto the DFR1154 (`esp32s3`, `dio`, `80m`, `16MB`):
   ```bash
   esptool.py --chip esp32s3 --baud 460800 \
     --before default_reset --after hard_reset write_flash -z \
     --flash_mode dio --flash_freq 80m --flash_size 16MB \
     0x0     USBWebCamera/bin/OV3660/0x0.bin \
     0x8000  USBWebCamera/bin/OV3660/0x8000.bin \
     0x10000 USBWebCamera/bin/OV3660/0x10000.bin
   ```
   *(Hold **BOOT**, tap **RST**, release **BOOT** if re-flashing later.)*
2. **Connect via a USB-C PD pass-through hub:**
   - Wall USB-C PD charger → hub **PD-IN**
   - Hub main upstream USB-C cable → **Arduino UNO Q** (negotiates `[host]` mode)
   - Flashed **DFR1154** → hub downstream USB-A port (enumerates as `303a:8000` on `/dev/video2`, since `/dev/video0..1` are Qualcomm's Venus codec)
3. **Run the web stream (`http://<board-ip>:8080`) or AI Vision LCD (`http://<board-ip>:7000`):**
   - `usb-camera-stream`: create with `arduino-app-cli app new usb-camera-stream --no-sketch`, copy `usb-camera-stream/{app.yaml,python/main.py}`, then `arduino-app-cli app start user:usb-camera-stream`.
   - `ai-vision-lcd`: scaffold Web UI assets with `arduino-app-cli app new ai-vision-lcd --from-app examples:inspirational/video-generic-object-detection`, copy `ai-vision-lcd/` + `DFRobot_LcdDisplay/src/DFRobot_LcdDisplay.{h,cpp}`, then `arduino-app-cli app start user:ai-vision-lcd`.
