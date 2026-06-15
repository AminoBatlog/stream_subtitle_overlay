from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from .audio import AudioCapture, resolve_recorder
from .config import SettingsStore
from .events import EventBus
from .logging_session import SessionLogger
from .text_filter import mask_sensitive_text
from .transcriber import TranscriptionJob, TranscriptionResult, WhisperTranscriber


class SessionController:
    def __init__(self, settings: SettingsStore, events: EventBus) -> None:
        self.settings = settings
        self.events = events
        self._lock = threading.RLock()
        self._capture: AudioCapture | None = None
        self._transcriber: Any | None = None
        self._logger: SessionLogger | None = None
        self._running = False
        self._stopping = False
        self._status = "已停止"
        self._stop_error: str | None = None
        self._finalized_ids: set[int] = set()
        self._sensitive_filter_enabled = True
        self._sensitive_words: list[str] = []

    def state(self) -> dict[str, Any]:
        with self._lock:
            return {
                "running": self._running,
                "stopping": self._stopping,
                "status": self._status,
            }

    def _publish(self, event: dict[str, Any]) -> None:
        self.events.publish_threadsafe(event)

    def _set_status(self, status: str) -> None:
        with self._lock:
            self._status = status
        self._publish({"type": "status", **self.state()})

    def refresh_sensitive_filter(self) -> None:
        config = self.settings.get()
        with self._lock:
            self._sensitive_filter_enabled = config.sensitive_filter_enabled
            self._sensitive_words = list(config.sensitive_words)

    def start(self) -> dict[str, Any]:
        with self._lock:
            if self._running or self._stopping:
                return self.state()
            config = self.settings.get()
            self._sensitive_filter_enabled = config.sensitive_filter_enabled
            self._sensitive_words = list(config.sensitive_words)
            _, device_name = resolve_recorder(config.device_id, config.device_kind)
            log_root = Path(config.log_directory).expanduser() if config.log_directory.strip() else None
            self._logger = (
                SessionLogger(device_name, root=log_root)
                if config.logging_enabled
                else None
            )
            self._finalized_ids.clear()
            self._stop_error = None
            stream_audio_only = config.recognition_engine == "aliyun"
            if config.recognition_engine == "aliyun":
                from .aliyun_transcriber import AliyunRealtimeTranscriber

                self._transcriber = AliyunRealtimeTranscriber(
                    config.aliyun_nls_appkey,
                    config.aliyun_nls_token,
                    config.sample_rate,
                    config.silence_ms,
                    self._on_result,
                    self._set_status,
                    self._on_error,
                )
            elif config.recognition_engine == "funasr":
                from .funasr_transcriber import FunASRTranscriber

                self._transcriber = FunASRTranscriber(
                    config.compute_preference,
                    config.initial_prompt,
                    self._on_result,
                    self._set_status,
                    self._on_error,
                )
            else:
                self._transcriber = WhisperTranscriber(
                    config.model_size,
                    config.compute_preference,
                    config.recognition_quality,
                    config.language_hint,
                    config.chinese_script,
                    config.initial_prompt,
                    self._on_result,
                    self._set_status,
                    self._on_error,
                )
            self._capture = AudioCapture(
                config.device_id,
                config.device_kind,
                config.sample_rate,
                config.audio_gain_db,
                config.silence_ms,
                config.partial_interval_ms,
                self._submit_partial,
                self._submit_final,
                self._on_error,
                self._submit_audio_chunk if stream_audio_only else None,
                stream_audio_only,
            )
            self._running = True
            self._status = "正在启动..."
            self._publish({"type": "clear"})
            try:
                self._transcriber.start()
                self._capture.start()
            except Exception:
                self._running = False
                self._cleanup()
                raise
            self._publish({"type": "status", **self.state()})
            return self.state()

    def stop(self) -> dict[str, Any]:
        with self._lock:
            if not self._running or self._stopping:
                self._publish({"type": "clear"})
                return self.state()
            self._stopping = True
            self._status = "正在停止..."
            capture = self._capture
            transcriber = self._transcriber
        if capture:
            capture.stop()
        try:
            if transcriber:
                transcriber.stop()
        finally:
            with self._lock:
                self._running = False
                self._stopping = False
                self._cleanup()
                self._status = self._stop_error or "已停止"
        self._publish({"type": "clear"})
        self._publish({"type": "status", **self.state()})
        return self.state()

    def _cleanup(self) -> None:
        if self._logger:
            self._logger.close()
        self._logger = None
        self._capture = None
        self._transcriber = None
        self._sensitive_words = []

    def _submit_partial(self, utterance_id, audio, audio_seconds) -> None:
        transcriber = self._transcriber
        if transcriber:
            transcriber.submit(
                TranscriptionJob("partial", utterance_id, audio, audio_seconds)
            )

    def _submit_final(self, utterance_id, audio, audio_seconds) -> None:
        transcriber = self._transcriber
        if transcriber:
            transcriber.submit(
                TranscriptionJob("final", utterance_id, audio, audio_seconds)
            )

    def _submit_audio_chunk(self, audio) -> None:
        transcriber = self._transcriber
        if transcriber:
            transcriber.submit_audio(audio)

    def _on_result(self, result: TranscriptionResult) -> None:
        with self._lock:
            if not self._running or result.utterance_id in self._finalized_ids:
                return
            sensitive_filter_enabled = self._sensitive_filter_enabled
            sensitive_words = list(self._sensitive_words)
            if result.kind == "final":
                self._finalized_ids.add(result.utterance_id)
                if result.text and self._logger:
                    self._logger.write(
                        result.text, result.language, result.audio_seconds
                    )
        filtered_text = mask_sensitive_text(
            result.text, sensitive_words, sensitive_filter_enabled
        ).text
        if filtered_text or result.kind == "final":
            self._publish(
                {
                    "type": "caption",
                    "kind": result.kind,
                    "utterance_id": result.utterance_id,
                    "text": filtered_text,
                    "language": result.language,
                }
            )

    def _on_error(self, message: str) -> None:
        error_status = f"错误: {message}"
        with self._lock:
            self._stop_error = error_status
        self._set_status(error_status)
        if self._running:
            threading.Thread(target=self.stop, name="session-stop", daemon=True).start()
