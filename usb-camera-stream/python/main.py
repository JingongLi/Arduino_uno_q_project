"""Live MJPEG web camera server for Arduino UNO Q + DFR1154 USB UVC Camera."""

import glob
import os
import threading
import time
import cv2
import uvicorn
from fastapi import FastAPI, Query, Response
from fastapi.responses import HTMLResponse, StreamingResponse

PORT = int(os.environ.get("PORT", "8080"))


def find_uvc_device() -> str:
    env_dev = os.environ.get("CAMERA_DEVICE")
    if env_dev:
        return env_dev
    for sys_path in sorted(glob.glob("/sys/class/video4linux/video*")):
        name_file = os.path.join(sys_path, "name")
        try:
            with open(name_file, "r", encoding="utf-8") as f:
                name = f.read().strip()
        except OSError:
            continue
        if any(k in name.lower() for k in ("uvc", "esp", "cam")):
            dev = "/dev/" + os.path.basename(sys_path)
            # Verify it supports video capture (skip metadata nodes like /dev/video3)
            cap = cv2.VideoCapture(dev, cv2.CAP_V4L2)
            ok = cap.isOpened()
            if ok:
                cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
                ret, _ = cap.read()
                cap.release()
                if ret:
                    return dev
            else:
                cap.release()
    return "/dev/video2"


class CameraStreamer:
    def __init__(self, width: int = 640, height: int = 480) -> None:
        self.device = find_uvc_device()
        self.width = width
        self.height = height
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._frame: bytes | None = None
        self._frame_id = 0
        self._fps = 0.0
        self._reconfig = False
        self._running = True
        self._thread = threading.Thread(target=self._capture_loop, daemon=True)
        self._thread.start()

    def set_resolution(self, width: int, height: int) -> None:
        with self._lock:
            self.width = width
            self.height = height
            self._reconfig = True

    def _open_capture(self) -> cv2.VideoCapture:
        cap = cv2.VideoCapture(self.device, cv2.CAP_V4L2)
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        return cap

    def _capture_loop(self) -> None:
        cap = self._open_capture()
        print(f"Opened camera {self.device} at {self.width}x{self.height}", flush=True)
        frames = 0
        t0 = time.monotonic()

        while self._running:
            with self._lock:
                need_reconfig = self._reconfig
                self._reconfig = False
            if need_reconfig:
                cap.release()
                cap = self._open_capture()
                print(f"Reconfigured camera {self.device} to {self.width}x{self.height}", flush=True)
                frames = 0
                t0 = time.monotonic()

            ret, img = cap.read()
            if not ret:
                time.sleep(0.1)
                cap.release()
                cap = self._open_capture()
                continue

            ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
            if not ok:
                continue

            frames += 1
            now = time.monotonic()
            if now - t0 >= 1.0:
                fps = frames / (now - t0)
                frames = 0
                t0 = now
            else:
                fps = None

            with self._cond:
                self._frame = buf.tobytes()
                self._frame_id += 1
                if fps is not None:
                    self._fps = fps
                self._cond.notify_all()

        cap.release()

    def get_frame(self, last_id: int = -1, timeout: float = 2.0) -> tuple[bytes | None, int]:
        with self._cond:
            if self._frame_id == last_id:
                self._cond.wait(timeout=timeout)
            return self._frame, self._frame_id

    @property
    def status(self) -> dict:
        with self._lock:
            return {
                "device": self.device,
                "width": self.width,
                "height": self.height,
                "fps": round(self._fps, 1),
                "frames": self._frame_id,
            }


app = FastAPI(title="UNO Q USB Camera Stream")
streamer = CameraStreamer(640, 480)

HTML_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>UNO Q — DFR1154 Live Stream</title>
<style>
  body { margin: 0; font-family: system-ui, -apple-system, sans-serif; background: #0f172a; color: #e2e8f0; display: flex; flex-direction: column; align-items: center; min-height: 100vh; padding: 20px; box-sizing: border-box; }
  h1 { font-size: 1.25rem; margin: 0 0 12px; color: #38bdf8; }
  .bar { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; margin-bottom: 14px; }
  button, a.btn { background: #1e293b; color: #e2e8f0; border: 1px solid #334155; border-radius: 6px; padding: 6px 12px; cursor: pointer; text-decoration: none; font-size: 0.9rem; }
  button:hover, a.btn:hover { background: #334155; }
  #stats { font-size: 0.85rem; color: #94a3b8; margin-left: 8px; }
  img { max-width: 100%; border-radius: 10px; border: 1px solid #334155; background: #000; box-shadow: 0 10px 30px rgba(0,0,0,0.4); }
</style>
</head>
<body>
  <h1>Arduino UNO Q &middot; DFR1154 ESP32-S3 USB Camera</h1>
  <div class="bar">
    <button onclick="setRes(320,240)">320&times;240</button>
    <button onclick="setRes(640,480)">640&times;480</button>
    <button onclick="setRes(1280,720)">1280&times;720</button>
    <a class="btn" href="/snapshot.jpg" download="unoq_snapshot.jpg">Snapshot</a>
    <span id="stats">Connecting...</span>
  </div>
  <img id="feed" src="/stream" alt="Live camera feed" />
  <script>
    async function setRes(w, h) {
      await fetch(`/resolution?w=${w}&h=${h}`, { method: 'POST' });
    }
    async function poll() {
      try {
        const r = await fetch('/status');
        const s = await r.json();
        document.getElementById('stats').textContent = `${s.device} | ${s.width}x${s.height} | ${s.fps} fps`;
      } catch (e) {}
    }
    setInterval(poll, 1000);
    poll();
  </script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return HTML_PAGE


@app.get("/status")
def status() -> dict:
    return streamer.status


@app.post("/resolution")
def resolution(w: int = Query(..., ge=160, le=1920), h: int = Query(..., ge=120, le=1080)) -> dict:
    streamer.set_resolution(w, h)
    return streamer.status


@app.get("/snapshot.jpg")
def snapshot() -> Response:
    frame, _ = streamer.get_frame(-1)
    if frame is None:
        return Response(status_code=503)
    return Response(content=frame, media_type="image/jpeg")


def mjpeg_generator():
    last_id = -1
    while True:
        frame, last_id = streamer.get_frame(last_id)
        if frame is None:
            continue
        yield (
            b"--frame\r\n"
            b"Content-Type: image/jpeg\r\n"
            b"Content-Length: " + str(len(frame)).encode() + b"\r\n\r\n"
            + frame + b"\r\n"
        )


@app.get("/stream")
def stream() -> StreamingResponse:
    return StreamingResponse(
        mjpeg_generator(),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


if __name__ == "__main__":
    print(f"Starting USB Camera Stream on http://0.0.0.0:{PORT}", flush=True)
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="warning")
