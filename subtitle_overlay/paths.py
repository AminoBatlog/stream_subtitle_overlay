from __future__ import annotations

import os
import sys
from pathlib import Path


def data_dir() -> Path:
    root = os.environ.get("SUBTITLE_OVERLAY_DATA_DIR")
    if root:
        return Path(root)
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "SubtitleOverlay"


def project_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def models_dir() -> Path:
    root = project_root() / "models"
    root.mkdir(parents=True, exist_ok=True)
    return root


def ensure_data_dirs() -> Path:
    root = data_dir()
    root.mkdir(parents=True, exist_ok=True)
    (root / "logs").mkdir(exist_ok=True)
    (root / "assets").mkdir(exist_ok=True)
    return root


def custom_bubble_path() -> Path:
    return ensure_data_dirs() / "assets" / "custom-bubble.png"
