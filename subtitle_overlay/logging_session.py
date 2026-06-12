from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from threading import Lock
from uuid import uuid4

from .paths import ensure_data_dirs


class SessionLogger:
    def __init__(self, device_name: str, root: Path | None = None) -> None:
        now = datetime.now().astimezone()
        folder = (root or ensure_data_dirs() / "logs") / now.strftime("%Y-%m-%d")
        folder.mkdir(parents=True, exist_ok=True)
        stem = f"session-{now.strftime('%H-%M-%S')}-{uuid4().hex[:6]}"
        self.session_id = uuid4().hex
        self.started_at = now
        self.device_name = device_name
        self.txt_path = folder / f"{stem}.txt"
        self.jsonl_path = folder / f"{stem}.jsonl"
        self._txt = self.txt_path.open("a", encoding="utf-8", buffering=1)
        self._jsonl = self.jsonl_path.open("a", encoding="utf-8", buffering=1)
        self._lock = Lock()

    def write(self, text: str, language: str | None, audio_seconds: float) -> None:
        timestamp = datetime.now().astimezone()
        record = {
            "session_id": self.session_id,
            "timestamp": timestamp.isoformat(timespec="milliseconds"),
            "audio_seconds": round(audio_seconds, 3),
            "device": self.device_name,
            "language": language or "unknown",
            "text": text.strip(),
        }
        with self._lock:
            self._txt.write(f"[{timestamp.strftime('%H:%M:%S')}] {record['text']}\n")
            self._jsonl.write(json.dumps(record, ensure_ascii=False) + "\n")

    def close(self) -> None:
        with self._lock:
            if not self._txt.closed:
                self._txt.close()
            if not self._jsonl.closed:
                self._jsonl.close()

