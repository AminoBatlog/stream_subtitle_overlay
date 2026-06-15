from __future__ import annotations

import json
import threading
import uuid
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

import numpy as np

from .transcriber import TranscriptionResult


NLS_URL = "wss://nls-gateway-cn-shanghai.aliyuncs.com/ws/v1"
NLS_SUCCESS = 20000000


class AliyunRealtimeTranscriber:
    def __init__(
        self,
        appkey: str,
        token: str,
        sample_rate: int,
        max_sentence_silence: int,
        on_result: Callable[[TranscriptionResult], None],
        on_status: Callable[[str], None],
        on_error: Callable[[str], None],
    ) -> None:
        self.appkey = appkey.strip()
        self.token = token.strip()
        self.sample_rate = sample_rate
        self.max_sentence_silence = max(200, min(2000, max_sentence_silence))
        self.on_result = on_result
        self.on_status = on_status
        self.on_error = on_error
        self._socket: Any | None = None
        self._receiver: threading.Thread | None = None
        self._lock = threading.RLock()
        self._send_lock = threading.Lock()
        self._stopped = False
        self._error_reported = False
        self._task_id = uuid.uuid4().hex

    def _command(self, name: str, payload: dict[str, Any] | None = None) -> str:
        message = {
            "header": {
                "appkey": self.appkey,
                "message_id": uuid.uuid4().hex,
                "task_id": self._task_id,
                "namespace": "SpeechTranscriber",
                "name": name,
            }
        }
        if payload is not None:
            message["payload"] = payload
        return json.dumps(message, ensure_ascii=False)

    def start(self) -> None:
        if not self.appkey or not self.token:
            raise RuntimeError("请填写阿里云智能语音交互的 Appkey 和 Token")
        try:
            import websocket
        except ImportError as exc:
            raise RuntimeError("WebSocket 依赖尚未安装，请重新运行 run.bat") from exc

        self.on_status("正在连接阿里云智能语音交互...")
        socket = websocket.create_connection(
            f"{NLS_URL}?token={quote(self.token, safe='')}", timeout=10
        )
        self._socket = socket
        try:
            socket.send(
                self._command(
                    "StartTranscription",
                    {
                        "format": "pcm",
                        "sample_rate": self.sample_rate,
                        "enable_intermediate_result": True,
                        "enable_punctuation_prediction": True,
                        "enable_inverse_text_normalization": True,
                        "max_sentence_silence": self.max_sentence_silence,
                    },
                )
            )
            while True:
                event = self._receive_event()
                name = event.get("header", {}).get("name")
                if name == "TranscriptionStarted":
                    break
                self._handle_event(event)
        except Exception:
            self._close_socket()
            raise
        socket.settimeout(1)
        self._receiver = threading.Thread(
            target=self._receive_loop, name="aliyun-nls", daemon=True
        )
        self._receiver.start()
        self.on_status("阿里云智能语音交互已连接")

    def stop(self) -> None:
        with self._lock:
            if self._stopped:
                return
            self._stopped = True
            socket = self._socket
        if socket:
            try:
                with self._send_lock:
                    socket.send(self._command("StopTranscription"))
            except Exception:
                pass
        if self._receiver and self._receiver.is_alive():
            self._receiver.join(timeout=3)
        self._close_socket()

    def submit_audio(self, audio: np.ndarray) -> None:
        with self._lock:
            socket = self._socket
            stopped = self._stopped
        if not socket or stopped:
            return
        pcm = np.asarray(
            np.clip(audio, -1.0, 1.0) * 32767.0, dtype="<i2"
        ).tobytes()
        try:
            import websocket

            with self._send_lock:
                socket.send(pcm, opcode=websocket.ABNF.OPCODE_BINARY)
        except Exception as exc:
            self._report_error(f"发送 NLS 音频失败: {exc}")

    def _receive_event(self) -> dict[str, Any]:
        if not self._socket:
            raise RuntimeError("NLS WebSocket 尚未连接")
        raw = self._socket.recv()
        if not raw:
            raise RuntimeError("NLS WebSocket 连接已关闭")
        event = json.loads(raw)
        header = event.get("header", {})
        status = header.get("status", NLS_SUCCESS)
        if status != NLS_SUCCESS:
            message = header.get("status_message") or header.get("status_text") or status
            raise RuntimeError(f"NLS 服务错误 {status}: {message}")
        return event

    def _receive_loop(self) -> None:
        try:
            while not self._stopped:
                try:
                    event = self._receive_event()
                except TimeoutError:
                    continue
                except Exception as exc:
                    if exc.__class__.__name__ == "WebSocketTimeoutException":
                        continue
                    raise
                if event.get("header", {}).get("name") == "TranscriptionCompleted":
                    break
                self._handle_event(event)
        except Exception as exc:
            self._report_error(str(exc))
        finally:
            self._close_socket()

    def _handle_event(self, event: dict[str, Any]) -> None:
        name = event.get("header", {}).get("name")
        if name not in {"TranscriptionResultChanged", "SentenceEnd"}:
            return
        payload = event.get("payload", {})
        text = str(payload.get("result", "")).strip()
        if not text:
            return
        self.on_result(
            TranscriptionResult(
                kind="final" if name == "SentenceEnd" else "partial",
                utterance_id=int(payload.get("index", 1)),
                text=text,
                language=None,
                audio_seconds=float(payload.get("time", 0)) / 1000.0,
            )
        )

    def _close_socket(self) -> None:
        with self._lock:
            socket = self._socket
            self._socket = None
        if socket:
            try:
                socket.close()
            except Exception:
                pass

    def _report_error(self, message: str) -> None:
        with self._lock:
            if self._error_reported or self._stopped:
                return
            self._error_reported = True
        self.on_error(f"阿里云智能语音交互失败: {message}")
