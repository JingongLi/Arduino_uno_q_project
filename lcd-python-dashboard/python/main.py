"""Hybrid Python + STM32 LCD Dashboard for Arduino UNO Q (DFR0997 via RouterBridge)."""

import glob
import os
import socket
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from arduino.app_utils import App, Bridge

LOCAL_TZ = ZoneInfo(os.environ.get("TZ", "America/Los_Angeles"))

# 24-bit RGB888 colors matching DFRobot_LcdDisplay.h
BLACK = 0x000000
WHITE = 0xFFFFFF
RED = 0xFF0000
GREEN = 0x00FF00
BLUE = 0x0000FF
CYAN = 0x00FFFF
YELLOW = 0xFFFF00
ORANGE = 0xFFA500
LIGHTGREY = 0xD3D3D3
DARKGREY = 0x404040
NAVY = 0x001B3A

FONT_LARGE = 0  # 24px
FONT_SMALL = 1  # 12px


class LcdClient:
    """Thin Python wrapper over STM32 DFRobot_LcdDisplay RPC methods."""

    def ping(self) -> bool:
        return bool(Bridge.call("lcd_ping"))

    def clean(self) -> None:
        Bridge.call("lcd_clean")

    def set_background(self, color: int) -> None:
        Bridge.call("lcd_bg_color", int(color))

    def draw_string(self, x: int, y: int, text: str, font_size: int, color: int) -> int:
        return int(Bridge.call("lcd_draw_string", int(x), int(y), str(text), int(font_size), int(color)))

    def update_string(self, obj_id: int, x: int, y: int, text: str, font_size: int, color: int) -> None:
        Bridge.call("lcd_update_string", int(obj_id), int(x), int(y), str(text), int(font_size), int(color))

    def create_bar(self, x: int, y: int, width: int, height: int, color: int) -> int:
        return int(Bridge.call("lcd_create_bar", int(x), int(y), int(width), int(height), int(color)))

    def set_bar(self, bar_id: int, value: int) -> None:
        val = max(0, min(100, int(value)))
        Bridge.call("lcd_set_bar", int(bar_id), val)

    def draw_line(self, x0: int, y0: int, x1: int, y1: int, width: int, color: int) -> int:
        return int(Bridge.call("lcd_draw_line", int(x0), int(y0), int(x1), int(y1), int(width), int(color)))

    def draw_rect(
        self,
        x: int,
        y: int,
        w: int,
        h: int,
        border_w: int,
        border_color: int,
        fill: int,
        fill_color: int,
        rounded: int,
    ) -> int:
        return int(
            Bridge.call(
                "lcd_draw_rect",
                int(x),
                int(y),
                int(w),
                int(h),
                int(border_w),
                int(border_color),
                int(fill),
                int(fill_color),
                int(rounded),
            )
        )


# --- Linux system telemetry helpers (stdlib only) ---
_prev_cpu = None


def read_cpu_percent() -> int:
    global _prev_cpu
    try:
        with open("/proc/stat", "r", encoding="utf-8") as f:
            parts = f.readline().split()
        vals = [int(v) for v in parts[1:8]]
        idle = vals[3] + vals[4]
        total = sum(vals)
        if _prev_cpu is None:
            _prev_cpu = (idle, total)
            return 0
        prev_idle, prev_total = _prev_cpu
        _prev_cpu = (idle, total)
        dt = total - prev_total
        if dt <= 0:
            return 0
        return max(0, min(100, int(round(100.0 * (dt - (idle - prev_idle)) / dt))))
    except Exception:
        return 0


def read_mem_info() -> tuple[int, int, int]:
    """Return (percent, used_mb, total_mb)."""
    info = {}
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                key, rest = line.split(":", 1)
                info[key.strip()] = int(rest.strip().split()[0])
        total_kb = info.get("MemTotal", 1)
        avail_kb = info.get("MemAvailable", info.get("MemFree", 0))
        used_kb = max(0, total_kb - avail_kb)
        pct = int(round(100.0 * used_kb / total_kb))
        return max(0, min(100, pct)), used_kb // 1024, total_kb // 1024
    except Exception:
        return 0, 0, 0


def read_soc_temp_c() -> float | None:
    temps = []
    for path in glob.glob("/sys/class/thermal/thermal_zone*/temp"):
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = int(f.read().strip())
            c = raw / 1000.0 if raw > 1000 else float(raw)
            if 5.0 <= c <= 120.0:
                temps.append(c)
        except Exception:
            pass
    return max(temps) if temps else None


def read_uptime_str() -> str:
    try:
        with open("/proc/uptime", "r", encoding="utf-8") as f:
            secs = int(float(f.read().split()[0]))
        h, rem = divmod(secs, 3600)
        m, s = divmod(rem, 60)
        return f"{h:02d}h {m:02d}m {s:02d}s"
    except Exception:
        return "n/a"


def read_load_str() -> str:
    try:
        with open("/proc/loadavg", "r", encoding="utf-8") as f:
            p = f.read().split()
        return f"{p[0]} {p[1]}"
    except Exception:
        return "n/a"


# --- Dashboard state ---
lcd = LcdClient()
initialized = False
ui = {}
tick = 0


def init_dashboard() -> bool:
    global initialized, ui
    print("Waiting for STM32 LCD Bridge...", flush=True)
    for _ in range(15):
        try:
            if lcd.ping():
                break
        except Exception as exc:
            print(f"Bridge not ready yet: {exc}", flush=True)
        time.sleep(1)

    # Prime CPU delta
    read_cpu_percent()

    lcd.clean()
    time.sleep(0.3)
    lcd.set_background(BLACK)

    # Header bar
    lcd.draw_rect(0, 0, 320, 38, 0, NAVY, 1, NAVY, 0)
    lcd.draw_string(10, 7, "UNO Q Monitor", FONT_LARGE, CYAN)
    ui["clock"] = lcd.draw_string(210, 12, "00:00:00", FONT_SMALL, WHITE)

    # Row 1: CPU
    lcd.draw_string(10, 52, "CPU", FONT_SMALL, ORANGE)
    ui["cpu_bar"] = lcd.create_bar(65, 52, 165, 16, ORANGE)
    ui["cpu_txt"] = lcd.draw_string(240, 52, "  0%", FONT_SMALL, ORANGE)

    # Row 2: RAM
    lcd.draw_string(10, 92, "RAM", FONT_SMALL, GREEN)
    ui["ram_bar"] = lcd.create_bar(65, 92, 165, 16, GREEN)
    ui["ram_txt"] = lcd.draw_string(240, 92, "  0%", FONT_SMALL, GREEN)

    # Row 3: SoC Temp
    lcd.draw_string(10, 132, "TMP", FONT_SMALL, RED)
    ui["tmp_bar"] = lcd.create_bar(65, 132, 165, 16, RED)
    ui["tmp_txt"] = lcd.draw_string(240, 132, "--.-C", FONT_SMALL, RED)

    # Divider + live footer stats
    lcd.draw_line(10, 168, 310, 168, 1, DARKGREY)
    ui["mem_detail"] = lcd.draw_string(10, 178, "RAM: --- / --- MB", FONT_SMALL, LIGHTGREY)
    ui["uptime"] = lcd.draw_string(10, 198, "Up: 00h 00m 00s", FONT_SMALL, LIGHTGREY)
    ui["status"] = lcd.draw_string(10, 218, f"Host: {socket.gethostname()} | Bridge OK", FONT_SMALL, YELLOW)

    initialized = True
    print("LCD dashboard initialized!", flush=True)
    return True


def loop():
    global tick
    if not initialized:
        init_dashboard()

    cpu_pct = read_cpu_percent()
    ram_pct, ram_used, ram_total = read_mem_info()
    temp_c = read_soc_temp_c()
    now_str = datetime.now(LOCAL_TZ).strftime("%H:%M:%S")

    lcd.update_string(ui["clock"], 210, 12, now_str, FONT_SMALL, WHITE)

    lcd.set_bar(ui["cpu_bar"], cpu_pct)
    lcd.update_string(ui["cpu_txt"], 240, 52, f"{cpu_pct:3d}%", FONT_SMALL, ORANGE)

    lcd.set_bar(ui["ram_bar"], ram_pct)
    lcd.update_string(ui["ram_txt"], 240, 92, f"{ram_pct:3d}%", FONT_SMALL, GREEN)

    if temp_c is not None:
        lcd.set_bar(ui["tmp_bar"], int(round(temp_c)))
        lcd.update_string(ui["tmp_txt"], 240, 132, f"{temp_c:4.1f}C", FONT_SMALL, RED)
    else:
        lcd.set_bar(ui["tmp_bar"], 0)
        lcd.update_string(ui["tmp_txt"], 240, 132, "N/A", FONT_SMALL, LIGHTGREY)

    lcd.update_string(ui["mem_detail"], 10, 178, f"RAM: {ram_used}/{ram_total} MB | Load: {read_load_str()}", FONT_SMALL, LIGHTGREY)
    lcd.update_string(ui["uptime"], 10, 198, f"Up: {read_uptime_str()} | Tick #{tick}", FONT_SMALL, LIGHTGREY)

    if tick % 5 == 0:
        print(f"[{now_str}] CPU={cpu_pct}% RAM={ram_pct}% ({ram_used}/{ram_total}MB) TEMP={temp_c}", flush=True)

    tick += 1
    time.sleep(2)


App.run(user_loop=loop)
