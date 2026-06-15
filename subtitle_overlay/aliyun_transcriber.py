from __future__ import annotations

import json
import logging
import queue
import threading
import time
import uuid
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

import numpy as np

from .transcriber import TranscriptionResult


NLS_URL = "wss://nls-gateway-cn-shanghai.aliyuncs.com/ws/v1"
NLS_HOST = "nls-gateway-cn-shanghai.aliyuncs.com"
NLS_SUCCESS = 20000000
logger = logging.getLogger(__name__)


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
        self._sender: threading.Thread | None = None
        self._audio_queue: queue.Queue[bytes | None] = queue.Queue(maxsize=100)
        self._lock = threading.RLock()
        self._send_lock = threading.Lock()
        self._reconnect_lock = threading.Lock()
        self._stopped = False
        self._error_reported = False
        self._task_id = uuid.uuid4().hex
        self._last_sentence_index = 0
        self._index_offset = 0
        self._connected_at = 0.0
        self._sent_audio_bytes = 0
        self._pending_sentences: dict[int, tuple[str, float]] = {}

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
        logger.info("Connecting to Aliyun NLS, proxy=bypassed")
        self._connect()
        self._receiver = threading.Thread(
            target=self._receive_loop, name="aliyun-nls", daemon=True
        )
        self._receiver.start()
        self._sender = threading.Thread(
            target=self._send_loop, name="aliyun-nls-send", daemon=True
        )
        self._sender.start()
        logger.info("Aliyun NLS connected, task_id=%s", self._task_id)
        self.on_status("阿里云智能语音交互已连接")

    def _connect(self) -> None:
        import websocket

        self._task_id = uuid.uuid4().hex
        socket = websocket.create_connection(
            f"{NLS_URL}?token={quote(self.token, safe='')}",
            timeout=10,
            http_no_proxy=[NLS_HOST],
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
        self._connected_at = time.monotonic()
        self._sent_audio_bytes = 0

    def stop(self) -> None:
        with self._lock:
            if self._stopped:
                return
            self._stopped = True
            socket = self._socket
        logger.info("Stopping Aliyun NLS, task_id=%s", self._task_id)
        try:
            self._audio_queue.put_nowait(None)
        except queue.Full:
            try:
                self._audio_queue.get_nowait()
            except queue.Empty:
                pass
            self._audio_queue.put_nowait(None)
        if self._sender and self._sender.is_alive():
            self._sender.join(timeout=3)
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
            self._audio_queue.put_nowait(pcm)
        except queue.Full:
            self._report_error("NLS 网络发送速度过慢，音频缓冲已满")

    def _send_loop(self) -> None:
        try:
            import websocket

            while True:
                pcm = self._audio_queue.get()
                if pcm is None:
                    break
                with self._lock:
                    socket = self._socket
                if not socket:
                    if not self._reconnect("连接已关闭", socket):
                        break
                    with self._lock:
                        socket = self._socket
                try:
                    with self._send_lock:
                        socket.send(pcm, opcode=websocket.ABNF.OPCODE_BINARY)
                    self._sent_audio_bytes += len(pcm)
                except Exception as exc:
                    if not self._reconnect(f"发送失败: {exc}", socket):
                        break
                    self._audio_queue.put_nowait(pcm)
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
        while not self._stopped:
            try:
                with self._lock:
                    socket = self._socket
                try:
                    event = self._receive_event()
                except TimeoutError:
                    continue
                except Exception as exc:
                    if exc.__class__.__name__ == "WebSocketTimeoutException":
                        continue
                    raise
                if event.get("header", {}).get("name") == "TranscriptionCompleted":
                    if not self._stopped:
                        self._reconnect("服务端提前结束识别", socket)
                    continue
                self._handle_event(event)
            except Exception as exc:
                if not self._reconnect(str(exc), socket):
                    break

    def _reconnect(self, reason: str, failed_socket: Any | None) -> bool:
        if self._stopped:
            return False
        with self._reconnect_lock:
            if self._stopped:
                return False
            with self._lock:
                current_socket = self._socket
            if current_socket is not None and current_socket is not failed_socket:
                logger.info("Aliyun NLS was already reconnected by another worker")
                return True
            logger.warning(
                "Aliyun NLS connection interrupted, task_id=%s, connected=%.1fs, audio_sent=%.1fs, close_status=%s, reason=%s",
                self._task_id,
                max(0.0, time.monotonic() - self._connected_at),
                self._sent_audio_bytes / (self.sample_rate * 2),
                self._socket_close_status(failed_socket),
                reason,
            )
            self._finalize_pending_sentences()
            self._close_socket()
            self._index_offset += self._last_sentence_index
            self._last_sentence_index = 0
            last_error = reason
            for attempt in range(1, 4):
                logger.info("Aliyun NLS reconnect attempt %d/3", attempt)
                self.on_status(f"阿里云连接中断，正在重连 ({attempt}/3)...")
                if attempt > 1:
                    time.sleep(attempt)
                try:
                    self._connect()
                    logger.info(
                        "Aliyun NLS reconnected successfully, task_id=%s",
                        self._task_id,
                    )
                    self.on_status("阿里云智能语音交互已重新连接")
                    return True
                except Exception as exc:
                    last_error = str(exc)
                    logger.warning(
                        "Aliyun NLS reconnect attempt %d/3 failed: %s",
                        attempt,
                        last_error,
                    )
            logger.error("Aliyun NLS reconnect failed after 3 attempts: %s", last_error)
            self._report_error(f"NLS 自动重连失败: {last_error}")
            return False

    @staticmethod
    def _socket_close_status(socket: Any | None) -> str:
        if socket is None:
            return "unavailable"
        status = getattr(socket, "status", None)
        if status is None:
            status = getattr(socket, "close_status_code", None)
        connected = getattr(socket, "connected", None)
        return f"code={status}, connected={connected}"

    def _handle_event(self, event: dict[str, Any]) -> None:
        name = event.get("header", {}).get("name")
        if name not in {"TranscriptionResultChanged", "SentenceEnd"}:
            return
        payload = event.get("payload", {})
        text = str(payload.get("result", "")).strip()
        if not text:
            return
        sentence_index = int(payload.get("index", 1))
        self._last_sentence_index = max(self._last_sentence_index, sentence_index)
        audio_seconds = float(payload.get("time", 0)) / 1000.0
        if name == "SentenceEnd":
            self._pending_sentences.pop(sentence_index, None)
        else:
            self._pending_sentences[sentence_index] = (text, audio_seconds)
        self.on_result(
            TranscriptionResult(
                kind="final" if name == "SentenceEnd" else "partial",
                utterance_id=self._index_offset + sentence_index,
                text=text,
                language=None,
                audio_seconds=audio_seconds,
            )
        )

    def _finalize_pending_sentences(self) -> None:
        pending = sorted(self._pending_sentences.items())
        self._pending_sentences.clear()
        for sentence_index, (text, audio_seconds) in pending:
            logger.info(
                "Finalizing interrupted NLS sentence before reconnect, index=%d",
                sentence_index,
            )
            self.on_result(
                TranscriptionResult(
                    kind="final",
                    utterance_id=self._index_offset + sentence_index,
                    text=text,
                    language=None,
                    audio_seconds=audio_seconds,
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
        logger.error("Aliyun NLS fatal error: %s", message)
        self.on_error(f"阿里云智能语音交互失败: {message}")
