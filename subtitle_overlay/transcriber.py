from __future__ import annotations

import logging
import queue
import re
import threading
from dataclasses import dataclass
from typing import Callable

import numpy as np

from .paths import models_dir

logger = logging.getLogger(__name__)


@dataclass
class TranscriptionJob:
    kind: str
    utterance_id: int
    audio: np.ndarray
    audio_seconds: float


@dataclass
class TranscriptionResult:
    kind: str
    utterance_id: int
    text: str
    language: str | None
    audio_seconds: float


class WhisperTranscriber:
    def __init__(
        self,
        model_size: str,
        compute_preference: str,
        recognition_quality: str,
        language_hint: str,
        chinese_script: str,
        initial_prompt: str,
        on_result: Callable[[TranscriptionResult], None],
        on_status: Callable[[str], None],
        on_error: Callable[[str], None],
    ) -> None:
        self.model_size = model_size
        self.compute_preference = compute_preference
        self.recognition_quality = recognition_quality
        self.language_hint = language_hint
        self.chinese_script = chinese_script
        self.initial_prompt = initial_prompt.strip() or None
        self._opencc = None
        self.on_result = on_result
        self.on_status = on_status
        self.on_error = on_error
        self._jobs: queue.Queue[TranscriptionJob | None] = queue.Queue(maxsize=3)
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="whisper", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        while True:
            try:
                self._jobs.put(None, timeout=0.2)
                break
            except queue.Full:
                if not self._thread or not self._thread.is_alive():
                    break
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=10)

    def submit(self, job: TranscriptionJob) -> None:
        if self._stop.is_set():
            return
        if job.kind == "partial":
            # Partial results are disposable; keep final jobs and the newest snapshot.
            try:
                self._jobs.put_nowait(job)
            except queue.Full:
                return
        else:
            while True:
                try:
                    self._jobs.put(job, timeout=0.2)
                    return
                except queue.Full:
                    if self._stop.is_set():
                        return

    def _load_model(self):
        from faster_whisper import WhisperModel

        model_root = models_dir()
        local_model = model_root / self.model_size
        model_source = str(local_model) if local_model.is_dir() else self.model_size
        preference = self.compute_preference
        attempts = []
        if preference in {"auto", "cuda"}:
            attempts.append(("cuda", "float16"))
        if preference in {"auto", "cpu"}:
            attempts.append(("cpu", "int8"))
        last_error: Exception | None = None
        for device, compute_type in attempts:
            try:
                self.on_status(f"正在加载 {self.model_size} 模型 ({device})...")
                return WhisperModel(
                    model_source,
                    device=device,
                    compute_type=compute_type,
                    download_root=str(model_root),
                ), device
            except Exception as exc:
                last_error = exc
                logger.warning("Could not load Whisper on %s: %s", device, exc)
        raise RuntimeError(f"无法加载语音识别模型: {last_error}")

    def _normalize_text(self, text: str, language: str | None) -> str:
        if not text or language != "zh" or self.chinese_script != "simplified":
            return text
        from opencc import OpenCC

        if self._opencc is None:
            self._opencc = OpenCC("t2s")
        return self._opencc.convert(text)

    @staticmethod
    def _remove_pathological_repetition(text: str) -> str:
        text = text.strip()
        if not text:
            return text
        # Whisper can loop on a character or short phrase in noisy/silent audio.
        for unit_length in range(8, 0, -1):
            pattern = re.compile(rf"(.{{{unit_length}}})\1{{3,}}")
            text = pattern.sub(lambda match: match.group(1) * 2, text)
        return text.strip()

    @staticmethod
    def _segment_is_reliable(segment) -> bool:
        no_speech = float(getattr(segment, "no_speech_prob", 0.0))
        avg_logprob = float(getattr(segment, "avg_logprob", 0.0))
        compression = float(getattr(segment, "compression_ratio", 0.0))
        if no_speech > 0.7 and avg_logprob < -0.7:
            return False
        return compression <= 2.8

    def _run(self) -> None:
        try:
            model, device = self._load_model()
            self.on_status(f"识别模型已就绪 ({device})")
            while True:
                try:
                    job = self._jobs.get(timeout=0.2)
                except queue.Empty:
                    if self._stop.is_set():
                        break
                    continue
                if job is None:
                    break
                if job.kind == "partial":
                    beam_size = 1
                    best_of = 1
                else:
                    beam_size = {"fast": 1, "balanced": 3, "accurate": 5}[
                        self.recognition_quality
                    ]
                    best_of = beam_size
                segments, info = model.transcribe(
                    job.audio,
                    language=None if self.language_hint == "auto" else self.language_hint,
                    beam_size=beam_size,
                    best_of=best_of,
                    temperature=0.0,
                    condition_on_previous_text=False,
                    initial_prompt=self.initial_prompt,
                    repetition_penalty=1.1,
                    no_repeat_ngram_size=3,
                    compression_ratio_threshold=2.4,
                    log_prob_threshold=-1.0,
                    no_speech_threshold=0.6,
                    vad_filter=False,
                    multilingual=True,
                )
                accepted_segments = [
                    segment for segment in segments if self._segment_is_reliable(segment)
                ]
                text = "".join(segment.text for segment in accepted_segments).strip()
                language = getattr(info, "language", None)
                text = self._normalize_text(text, language)
                text = self._remove_pathological_repetition(text)
                self.on_result(
                    TranscriptionResult(
                        kind=job.kind,
                        utterance_id=job.utterance_id,
                        text=text,
                        language=language,
                        audio_seconds=job.audio_seconds,
                    )
                )
        except Exception as exc:
            logger.exception("Transcription failed")
            self.on_error(str(exc))
