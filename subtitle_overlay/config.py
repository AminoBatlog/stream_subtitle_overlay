from __future__ import annotations

import json
from pathlib import Path
from threading import RLock
from typing import Literal

from pydantic import BaseModel, Field

from .paths import ensure_data_dirs


class CaptionStyle(BaseModel):
    width: int = Field(1280, ge=320, le=7680)
    height: int = Field(240, ge=80, le=4320)
    font_family: str = "Microsoft YaHei"
    font_size: int = Field(42, ge=12, le=160)
    text_color: str = "#ffffff"
    outline_color: str = "#000000"
    outline_width: int = Field(3, ge=0, le=12)
    background_color: str = "#000000"
    background_opacity: float = Field(0.0, ge=0.0, le=1.0)
    text_align: Literal["left", "center", "right"] = "center"
    line_height: float = Field(1.3, ge=1.0, le=2.5)
    max_lines: int = Field(4, ge=1, le=20)
    caption_hold_seconds: float = Field(5.0, ge=0.0, le=120.0)
    caption_fade_ms: int = Field(800, ge=0, le=10000)
    bubble_enabled: bool = False
    bubble_corner: Literal["top-left", "top-right", "bottom-left", "bottom-right"] = "bottom-left"
    bubble_tail_size: int = Field(24, ge=8, le=80)
    bubble_radius: int = Field(18, ge=0, le=80)
    bubble_border_color: str = "#ffffff"
    bubble_border_width: int = Field(2, ge=0, le=12)
    bubble_padding_x: int = Field(24, ge=0, le=120)
    bubble_padding_y: int = Field(14, ge=0, le=80)


class AppSettings(BaseModel):
    device_id: str | None = None
    device_kind: Literal["microphone", "loopback"] = "microphone"
    recognition_engine: Literal["whisper", "funasr", "aliyun"] = "whisper"
    aliyun_nls_appkey: str = Field("", max_length=256)
    aliyun_nls_token: str = Field("", max_length=2048)
    model_size: str = "small"
    compute_preference: Literal["auto", "cuda", "cpu"] = "auto"
    recognition_quality: Literal["fast", "balanced", "accurate"] = "accurate"
    language_hint: Literal["auto", "zh", "en", "ja"] = "auto"
    chinese_script: Literal["simplified", "original"] = "simplified"
    initial_prompt: str = Field("", max_length=1000)
    sensitive_filter_enabled: bool = True
    sensitive_words: list[str] = Field(default_factory=list)
    logging_enabled: bool = True
    log_directory: str = Field("", max_length=1000)
    audio_gain_db: float = Field(0.0, ge=0.0, le=30.0)
    silence_ms: int = Field(700, ge=250, le=5000)
    partial_interval_ms: int = Field(700, ge=300, le=3000)
    sample_rate: int = 16000
    style: CaptionStyle = Field(default_factory=CaptionStyle)


class SettingsStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or ensure_data_dirs() / "settings.json"
        self._lock = RLock()
        self._settings = self._load()

    def _load(self) -> AppSettings:
        if not self.path.exists():
            return AppSettings()
        try:
            return AppSettings.model_validate_json(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return AppSettings()

    def get(self) -> AppSettings:
        with self._lock:
            return self._settings.model_copy(deep=True)

    def update(self, settings: AppSettings) -> AppSettings:
        with self._lock:
            self._settings = settings.model_copy(deep=True)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_suffix(".tmp")
            temp.write_text(
                json.dumps(settings.model_dump(mode="json"), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            temp.replace(self.path)
            return self.get()
