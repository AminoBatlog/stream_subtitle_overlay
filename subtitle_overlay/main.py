from __future__ import annotations

import argparse
import logging
import threading
import time
import urllib.request
import webbrowser

import uvicorn

from .web import create_app


HOST = "127.0.0.1"
PORT = 8765
BASE_URL = f"http://{HOST}:{PORT}"


def _post(path: str) -> None:
    try:
        request = urllib.request.Request(f"{BASE_URL}{path}", method="POST")
        urllib.request.urlopen(request, timeout=10).close()
    except Exception:
        logging.getLogger(__name__).exception("Tray action failed: %s", path)


def _tray_icon():
    from PIL import Image, ImageDraw

    image = Image.new("RGBA", (64, 64), (27, 35, 48, 255))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((6, 12, 58, 52), radius=8, fill=(41, 103, 199, 255))
    draw.rectangle((14, 23, 50, 28), fill="white")
    draw.rectangle((14, 35, 42, 40), fill="white")
    return image


def run_tray(server: uvicorn.Server) -> None:
    import pystray

    def open_settings(icon=None, item=None):
        webbrowser.open(f"{BASE_URL}/settings")

    def start_captions(icon=None, item=None):
        threading.Thread(target=_post, args=("/api/session/start",), daemon=True).start()

    def stop_captions(icon=None, item=None):
        threading.Thread(target=_post, args=("/api/session/stop",), daemon=True).start()

    def quit_app(icon, item=None):
        _post("/api/session/stop")
        server.should_exit = True
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("打开设置", open_settings, default=True),
        pystray.MenuItem("启动字幕", start_captions),
        pystray.MenuItem("停止字幕", stop_captions),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("退出", quit_app),
    )
    pystray.Icon("subtitle-overlay", _tray_icon(), "OBS 实时字幕", menu).run()


def main() -> None:
    global PORT, BASE_URL
    parser = argparse.ArgumentParser(description="OBS local live captions")
    parser.add_argument("--no-tray", action="store_true", help="run without a system tray icon")
    parser.add_argument("--no-browser", action="store_true", help="do not open the settings page")
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()

    PORT = args.port
    BASE_URL = f"http://{HOST}:{PORT}"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    config = uvicorn.Config(create_app(), host=HOST, port=PORT, log_level="info")
    server = uvicorn.Server(config)

    if args.no_tray:
        if not args.no_browser:
            threading.Thread(
                target=lambda: (time.sleep(1), webbrowser.open(f"{BASE_URL}/settings")),
                daemon=True,
            ).start()
        server.run()
        return

    server_thread = threading.Thread(target=server.run, name="web-server", daemon=True)
    server_thread.start()
    if not args.no_browser:
        time.sleep(0.8)
        webbrowser.open(f"{BASE_URL}/settings")
    try:
        run_tray(server)
    finally:
        server.should_exit = True
        server_thread.join(timeout=10)


if __name__ == "__main__":
    main()
