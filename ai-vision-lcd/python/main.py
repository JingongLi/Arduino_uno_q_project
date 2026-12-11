"""Arduino UNO Q AI Vision HUD: DFR1154 USB Camera + Edge Impulse + WebUI + DFR0997 LCD."""

import os
import threading
import time
from datetime import datetime, UTC
from zoneinfo import ZoneInfo

from arduino.app_utils import App, Bridge
from arduino.app_bricks.web_ui import WebUI
from arduino.app_bricks.video_objectdetection import VideoObjectDetection

LOCAL_TZ = ZoneInfo(os.environ.get("TZ", "America/Los_Angeles"))

# RGB888 colors matching DFRobot_LcdDisplay.h
BLACK = 0x000000
WHITE = 0xFFFFFF
RED = 0xFF0000
GREEN = 0x00FF00
CYAN = 0x00FFFF
YELLOW = 0xFFFF00
ORANGE = 0xFFA500
LIGHTGREY = 0xD3D3D3
DARKGREY = 0x404040
NAVY = 0x001B3A

FONT_LARGE = 0  # 24px
FONT_SMALL = 1  # 12px
ROW_COLORS = (GREEN, CYAN, ORANGE)
ROW_YS = (76, 116, 156)


class LcdClient:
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
        Bridge.call("lcd_set_bar", int(bar_id), max(0, min(100, int(value))))

    def draw_rect(self, x: int, y: int, w: int, h: int, bw: int, bc: int, fill: int, fc: int, rnd: int) -> int:
        return int(Bridge.call("lcd_draw_rect", int(x), int(y), int(w), int(h), int(bw), int(bc), int(fill), int(fc), int(rnd)))

    def draw_line(self, x0: int, y0: int, x1: int, y1: int, width: int, color: int) -> int:
        return int(Bridge.call("lcd_draw_line", int(x0), int(y0), int(x1), int(y1), int(width), int(color)))


# Shared detection state between Edge Impulse callback and LCD renderer thread
state_lock = threading.Lock()
state = {
    "items": [],          # list of (label, pct) sorted desc
    "total_objs": 0,
    "last_seen_ts": 0.0,
    "last_summary": "Waiting for objects...",
    "threshold_pct": 50,
}


def to_pct(conf) -> int:
    try:
        val = float(conf)
    except (TypeError, ValueError):
        return 0
    if val <= 1.0:
        val *= 100.0
    return max(0, min(100, int(round(val))))


def lcd_worker() -> None:
    lcd = LcdClient()
    print("[LCD] Waiting for STM32 RouterBridge...", flush=True)
    for _ in range(25):
        try:
            if lcd.ping():
                break
        except Exception as exc:
            print(f"[LCD] Bridge not ready yet: {exc}", flush=True)
        time.sleep(1)

    try:
        lcd.clean()
        time.sleep(0.3)
        lcd.set_background(BLACK)

        # Header bar
        lcd.draw_rect(0, 0, 320, 38, 0, NAVY, 1, NAVY, 0)
        lcd.draw_string(10, 7, "AI Vision HUD", FONT_LARGE, CYAN)
        clock_id = lcd.draw_string(215, 12, "00:00:00", FONT_SMALL, WHITE)

        # Status summary row
        status_id = lcd.draw_string(10, 46, "Scanning... (Th: 50%)", FONT_SMALL, YELLOW)

        # Top-3 detection rows (label + confidence bar + %)
        row_widgets = []
        for idx, y in enumerate(ROW_YS):
            col = ROW_COLORS[idx]
            lbl_id = lcd.draw_string(10, y, "---", FONT_SMALL, col)
            bar_id = lcd.create_bar(115, y, 135, 16, col)
            pct_id = lcd.draw_string(258, y, "  0%", FONT_SMALL, col)
            row_widgets.append((lbl_id, bar_id, pct_id, y, col))

        # Footer divider + last detection + hardware tag
        lcd.draw_line(10, 190, 310, 190, 1, DARKGREY)
        last_id = lcd.draw_string(10, 200, "Last: Waiting for objects...", FONT_SMALL, LIGHTGREY)
        lcd.draw_string(10, 220, "DFR1154 + EdgeImpulse + Bridge", FONT_SMALL, DARKGREY)
        print("[LCD] AI Vision HUD initialized!", flush=True)
    except Exception as exc:
        print(f"[LCD] Init error: {exc}", flush=True)
        return

    prev_clock = ""
    prev_status = ""
    prev_rows = [("", -1)] * 3
    prev_last = ""

    while True:
        try:
            now_mono = time.monotonic()
            now_str = datetime.now(LOCAL_TZ).strftime("%H:%M:%S")

            with state_lock:
                age = now_mono - state["last_seen_ts"]
                th_pct = state["threshold_pct"]
                last_summary = state["last_summary"]
                if age <= 2.5 and state["items"]:
                    items = list(state["items"][:3])
                    total_objs = state["total_objs"]
                else:
                    items = []
                    total_objs = 0

            if now_str != prev_clock:
                lcd.update_string(clock_id, 215, 12, now_str, FONT_SMALL, WHITE)
                prev_clock = now_str

            status_txt = (
                f"Detected: {total_objs} obj | Th: {th_pct}%"
                if total_objs > 0
                else f"Scanning... | Th: {th_pct}%"
            )
            if status_txt != prev_status:
                lcd.update_string(status_id, 10, 46, status_txt, FONT_SMALL, YELLOW if total_objs > 0 else LIGHTGREY)
                prev_status = status_txt

            for idx, (lbl_id, bar_id, pct_id, y, col) in enumerate(row_widgets):
                if idx < len(items):
                    raw_lbl, pct = items[idx]
                    lbl = raw_lbl[:11]
                else:
                    lbl, pct = "---", 0

                if (lbl, pct) != prev_rows[idx]:
                    lcd.update_string(lbl_id, 10, y, lbl, FONT_SMALL, col if pct > 0 else DARKGREY)
                    lcd.set_bar(bar_id, pct)
                    lcd.update_string(pct_id, 258, y, f"{pct:3d}%", FONT_SMALL, col if pct > 0 else DARKGREY)
                    prev_rows[idx] = (lbl, pct)

            footer_txt = f"Last: {last_summary}"[:36]
            if footer_txt != prev_last:
                lcd.update_string(last_id, 10, 200, footer_txt, FONT_SMALL, LIGHTGREY)
                prev_last = footer_txt
        except Exception as exc:
            print(f"[LCD] Update error: {exc}", flush=True)

        time.sleep(0.5)


# --- Wire up WebUI + VideoObjectDetection ---
ui = WebUI()
detection_stream = VideoObjectDetection(confidence=0.5, debounce_sec=0.0)


def handle_threshold(sid, threshold):
    detection_stream.override_threshold(threshold)
    with state_lock:
        state["threshold_pct"] = to_pct(threshold)


ui.on_message("override_th", handle_threshold)


def send_detections_to_ui(detections: dict):
    parsed = []
    total = 0
    for key, values in detections.items():
        best_pct = 0
        for value in values:
            conf = value.get("confidence")
            pct = to_pct(conf)
            if pct > best_pct:
                best_pct = pct
            total += 1
            entry = {
                "content": key,
                "confidence": conf,
                "timestamp": datetime.now(UTC).isoformat(),
            }
            ui.send_message("detection", message=entry)
        if values:
            parsed.append((str(key), best_pct))

    if parsed:
        parsed.sort(key=lambda pair: pair[1], reverse=True)
        top_lbl, top_pct = parsed[0]
        now_local = datetime.now(LOCAL_TZ).strftime("%H:%M:%S")
        with state_lock:
            state["items"] = parsed
            state["total_objs"] = total
            state["last_seen_ts"] = time.monotonic()
            state["last_summary"] = f"{top_lbl} ({top_pct}%) {now_local}"


detection_stream.on_detect_all(send_detections_to_ui)

# Start LCD HUD worker thread alongside WebUI + VideoObjectDetection
threading.Thread(target=lcd_worker, daemon=True).start()

App.run()
