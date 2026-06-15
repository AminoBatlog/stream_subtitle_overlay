from __future__ import annotations

import json
from pathlib import Path
from threading import RLock
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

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
    bubble_mode: Literal["built-in", "custom"] = "built-in"
    bubble_image_fit: Literal["stretch", "contain", "cover"] = "stretch"
    bubble_image_revision: int = Field(0, ge=0)
    bubble_width: int = Field(1280, ge=160, le=7680)
    bubble_height: int = Field(240, ge=80, le=4320)
    caption_area_x: float = Field(0.04, ge=0.0, le=0.95)
    caption_area_y: float = Field(0.08, ge=0.0, le=0.95)
    caption_area_width: float = Field(0.92, ge=0.05, le=1.0)
    caption_area_height: float = Field(0.78, ge=0.05, le=1.0)
    bubble_corner: Literal["top-left", "top-right", "bottom-left", "bottom-right"] = "bottom-left"
    bubble_tail_size: int = Field(24, ge=8, le=80)
    bubble_radius: int = Field(18, ge=0, le=80)
    bubble_border_color: str = "#ffffff"
    bubble_border_width: int = Field(2, ge=0, le=12)
    bubble_padding_x: int = Field(24, ge=0, le=120)
    bubble_padding_y: int = Field(14, ge=0, le=80)

    @model_validator(mode="before")
    @classmethod
    def migrate_bubble_dimensions(cls, value: Any) -> Any:
        if isinstance(value, dict):
            value = dict(value)
            value.setdefault("bubble_width", value.get("width", 1280))
            value.setdefault("bubble_height", value.get("height", 240))
        return value

    @model_validator(mode="after")
    def validate_caption_area(self):
        if self.caption_area_x + self.caption_area_width > 1.000001:
            raise ValueError("字幕区域横向范围不能超出气泡")
        if self.caption_area_y + self.caption_area_height > 1.000001:
            raise ValueError("字幕区域纵向范围不能超出气泡")
        return self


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
