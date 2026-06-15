from __future__ import annotations

import asyncio
import io
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .audio import list_audio_devices
from .config import AppSettings, SettingsStore
from .events import EventBus
from .paths import custom_bubble_path
from .session import SessionController


PACKAGE_DIR = Path(__file__).parent


def select_directory(initial_directory: str = "") -> str | None:
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        selected = filedialog.askdirectory(
            title="选择字幕日志保存目录",
            initialdir=initial_directory or None,
            mustexist=False,
            parent=root,
        )
        return selected or None
    finally:
        root.destroy()


def create_app(
    settings: SettingsStore | None = None,
    events: EventBus | None = None,
    session: SessionController | None = None,
) -> FastAPI:
    settings = settings or SettingsStore()
    events = events or EventBus()
    session = session or SessionController(settings, events)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        events.bind_loop(asyncio.get_running_loop())
        yield
        await asyncio.to_thread(session.stop)

    app = FastAPI(title="Subtitle Overlay", lifespan=lifespan)
    app.state.settings = settings
    app.state.events = events
    app.state.session = session
    app.mount("/static", StaticFiles(directory=PACKAGE_DIR / "static"), name="static")

    @app.get("/", include_in_schema=False)
    async def root():
        return RedirectResponse("/settings")

    @app.get("/settings", include_in_schema=False)
    async def settings_page():
        return FileResponse(PACKAGE_DIR / "templates" / "settings.html")

    @app.get("/overlay", include_in_schema=False)
    async def overlay_page():
        return FileResponse(PACKAGE_DIR / "templates" / "overlay.html")

    @app.get("/api/settings")
    async def get_settings():
        return settings.get()

    @app.put("/api/settings")
    async def put_settings(value: AppSettings):
        saved = settings.update(value)
        if hasattr(session, "refresh_sensitive_filter"):
            session.refresh_sensitive_filter()
        await events.publish({"type": "settings", "settings": saved.model_dump(mode="json")})
        return saved

    @app.get("/api/assets/custom-bubble")
    async def custom_bubble_asset():
        path = custom_bubble_path()
        if not path.is_file():
            raise HTTPException(status_code=404, detail="尚未上传自定义气泡图片")
        return FileResponse(path, media_type="image/png")

    @app.post("/api/assets/custom-bubble")
    async def upload_custom_bubble(request: Request):
        content_type = request.headers.get("content-type", "").split(";", 1)[0]
        if content_type not in {"image/png", "image/webp", "image/jpeg"}:
            raise HTTPException(status_code=415, detail="仅支持 PNG、WebP 或 JPEG 图片")
        content = await request.body()
        if not content or len(content) > 10 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="图片不能为空且大小不能超过 10 MB")
        try:
            from PIL import Image, UnidentifiedImageError

            with Image.open(io.BytesIO(content)) as image:
                image.load()
                if image.width > 8192 or image.height > 8192:
                    raise HTTPException(status_code=413, detail="图片宽高不能超过 8192 像素")
                converted = image.convert("RGBA")
        except HTTPException:
            raise
        except (OSError, UnidentifiedImageError) as exc:
            raise HTTPException(status_code=400, detail="无法识别该图片文件") from exc
        path = custom_bubble_path()
        temp = path.with_suffix(".tmp.png")
        converted.save(temp, format="PNG", optimize=True)
        temp.replace(path)
        value = settings.get()
        value.style.bubble_enabled = True
        value.style.bubble_mode = "custom"
        value.style.bubble_height = max(
            80,
            min(1080, round(value.style.bubble_width * converted.height / converted.width)),
        )
        value.style.width = value.style.bubble_width
        value.style.height = value.style.bubble_height
        value.style.bubble_image_revision += 1
        saved = settings.update(value)
        await events.publish({"type": "settings", "settings": saved.model_dump(mode="json")})
        return {
            "uploaded": True,
            "url": f"/api/assets/custom-bubble?v={saved.style.bubble_image_revision}",
            "settings": saved,
        }

    @app.delete("/api/assets/custom-bubble")
    async def delete_custom_bubble():
        path = custom_bubble_path()
        path.unlink(missing_ok=True)
        value = settings.get()
        value.style.bubble_mode = "built-in"
        value.style.bubble_image_revision += 1
        saved = settings.update(value)
        await events.publish({"type": "settings", "settings": saved.model_dump(mode="json")})
        return {"deleted": True, "settings": saved}

    @app.get("/api/devices")
    async def devices():
        try:
            return await asyncio.to_thread(list_audio_devices)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/dialog/select-log-directory")
    async def select_log_directory(initial_directory: str = ""):
        current = initial_directory or settings.get().log_directory
        try:
            selected = await asyncio.to_thread(select_directory, current)
            return {"path": selected}
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"无法打开目录选择器: {exc}") from exc

    @app.get("/api/session")
    async def get_session():
        return session.state()

    @app.post("/api/session/start")
    async def start_session():
        try:
            return await asyncio.to_thread(session.start)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/session/stop")
    async def stop_session():
        return await asyncio.to_thread(session.stop)

    @app.websocket("/ws/overlay")
    async def overlay_socket(websocket: WebSocket):
        await websocket.accept()
        queue = events.subscribe()
        await websocket.send_json(
            {
                "type": "init",
                "settings": settings.get().model_dump(mode="json"),
                "session": session.state(),
            }
        )
        try:
            while True:
                event = await queue.get()
                await websocket.send_json(event)
        except WebSocketDisconnect:
            pass
        finally:
            events.unsubscribe(queue)

    return app
