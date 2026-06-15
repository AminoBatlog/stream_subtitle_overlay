from __future__ import annotations

import logging
import threading
import time
import warnings
from dataclasses import dataclass
from typing import Callable

import numpy as np

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AudioDevice:
    id: str
    name: str
    kind: str
    is_default: bool = False


def _soundcard():
    import soundcard as sc

    return sc


def list_audio_devices() -> list[AudioDevice]:
    sc = _soundcard()
    devices: list[AudioDevice] = []
    default_mic = sc.default_microphone()
    default_speaker = sc.default_speaker()

    for mic in sc.all_microphones(include_loopback=False):
        devices.append(
            AudioDevice(
                id=str(mic.id),
                name=mic.name,
                kind="microphone",
                is_default=bool(default_mic and mic.id == default_mic.id),
            )
        )
    for speaker in sc.all_speakers():
        devices.append(
            AudioDevice(
                id=str(speaker.id),
                name=f"{speaker.name} (系统输出)",
                kind="loopback",
                is_default=bool(default_speaker and speaker.id == default_speaker.id),
            )
        )
    return devices


def resolve_recorder(device_id: str | None, kind: str):
    sc = _soundcard()
    if kind == "loopback":
        speaker = sc.get_speaker(device_id) if device_id else sc.default_speaker()
        if speaker is None:
            raise RuntimeError("找不到可用的系统输出设备")
        return sc.get_microphone(str(speaker.id), include_loopback=True), speaker.name
    microphone = sc.get_microphone(device_id) if device_id else sc.default_microphone()
    if microphone is None:
        raise RuntimeError("找不到可用的麦克风")
    return microphone, microphone.name


class AudioCapture:
    def __init__(
        self,
        device_id: str | None,
        device_kind: str,
        sample_rate: int,
        gain_db: float,
        silence_ms: int,
        partial_interval_ms: int,
        on_partial: Callable[[int, np.ndarray, float], None],
        on_final: Callable[[int, np.ndarray, float], None],
        on_error: Callable[[str], None],
        on_chunk: Callable[[np.ndarray], None] | None = None,
        stream_audio_only: bool = False,
    ) -> None:
        self.device_id = device_id
        self.device_kind = device_kind
        self.sample_rate = sample_rate
        self.gain_db = gain_db
        self.silence_ms = silence_ms
        self.partial_interval_ms = partial_interval_ms
        self.on_partial = on_partial
        self.on_final = on_final
        self.on_error = on_error
        self.on_chunk = on_chunk
        self.stream_audio_only = stream_audio_only
        self.device_name = ""
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        _, self.device_name = resolve_recorder(self.device_id, self.device_kind)
        self._thread = threading.Thread(
            target=self._run, name="audio-capture", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3)

    @staticmethod
    def _mono(samples: np.ndarray) -> np.ndarray:
        data = np.asarray(samples, dtype=np.float32)
        if data.ndim == 2:
            data = data.mean(axis=1)
        return np.ascontiguousarray(data.flatten())

    @staticmethod
    def _apply_gain(samples: np.ndarray, gain_db: float) -> np.ndarray:
        if gain_db <= 0:
            return samples
        multiplier = 10.0 ** (gain_db / 20.0)
        return np.ascontiguousarray(
            np.clip(samples * multiplier, -1.0, 1.0), dtype=np.float32
        )

    def _run(self) -> None:
        chunk_ms = 100
        max_utterance_ms = 20000
        frames = max(1, self.sample_rate * chunk_ms // 1000)
        silence_chunks_needed = max(1, self.silence_ms // chunk_ms)
        partial_chunks = max(1, self.partial_interval_ms // chunk_ms)
        max_utterance_chunks = max(1, max_utterance_ms // chunk_ms)
        preroll: list[np.ndarray] = []
        speech: list[np.ndarray] = []
        silent_chunks = 0
        chunks_since_partial = 0
        utterance_id = 0
        captured_frames = 0

        try:
            microphone, self.device_name = resolve_recorder(
                self.device_id, self.device_kind
            )
            sc = _soundcard()
            with warnings.catch_warnings():
                warnings.filterwarnings(
                    "ignore",
                    message="data discontinuity in recording",
                    category=sc.SoundcardRuntimeWarning,
                )
                with microphone.recorder(
                    samplerate=self.sample_rate,
                    blocksize=frames * 4,
                ) as recorder:
                    while not self._stop.is_set():
                        chunk = self._mono(recorder.record(numframes=frames))
                        chunk = self._apply_gain(chunk, self.gain_db)
                        if self.on_chunk:
                            self.on_chunk(chunk)
                        if self.stream_audio_only:
                            continue
                        captured_frames += len(chunk)
                        rms = float(np.sqrt(np.mean(np.square(chunk)))) if len(chunk) else 0.0
                        # A conservative fixed floor works well for normalized WASAPI samples.
                        voiced = rms >= 0.008

                        if not speech:
                            preroll.append(chunk)
                            preroll = preroll[-2:]
                            if voiced:
                                utterance_id += 1
                                speech = list(preroll)
                                silent_chunks = 0
                                chunks_since_partial = 0
                            continue

                        speech.append(chunk)
                        chunks_since_partial += 1
                        silent_chunks = 0 if voiced else silent_chunks + 1
                        audio_seconds = captured_frames / self.sample_rate

                        if chunks_since_partial >= partial_chunks and silent_chunks < silence_chunks_needed:
                            self.on_partial(utterance_id, np.concatenate(speech), audio_seconds)
                            chunks_since_partial = 0

                        reached_max_length = len(speech) >= max_utterance_chunks
                        if silent_chunks >= silence_chunks_needed or reached_max_length:
                            trailing = silent_chunks * frames
                            combined = np.concatenate(speech)
                            if not reached_max_length and trailing < len(combined):
                                combined = combined[:-trailing]
                            if len(combined) >= self.sample_rate // 3:
                                self.on_final(utterance_id, combined, audio_seconds)
                            speech = []
                            preroll = [chunk] if reached_max_length and voiced else []
                            silent_chunks = 0

                    if speech:
                        combined = np.concatenate(speech)
                        if len(combined) >= self.sample_rate // 3:
                            self.on_final(
                                utterance_id, combined, captured_frames / self.sample_rate
                            )
        except Exception as exc:  # hardware failures need to reach the UI
            logger.exception("Audio capture failed")
            self.on_error(str(exc))
