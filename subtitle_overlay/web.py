from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .audio import list_audio_devices
from .config import AppSettings, SettingsStore
from .events import EventBus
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
