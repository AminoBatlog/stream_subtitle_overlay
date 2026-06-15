from __future__ import annotations

import logging
import os
import queue
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .paths import models_dir
from .transcriber import TranscriptionJob, TranscriptionResult

logger = logging.getLogger(__name__)


class FunASRTranscriber:
    def __init__(
        self,
        compute_preference: str,
        hotwords: str,
        on_result: Callable[[TranscriptionResult], None],
        on_status: Callable[[str], None],
        on_error: Callable[[str], None],
    ) -> None:
        self.compute_preference = compute_preference
        self.hotwords = hotwords.strip() or None
        self.on_result = on_result
        self.on_status = on_status
        self.on_error = on_error
        self._jobs: queue.Queue[TranscriptionJob | None] = queue.Queue(maxsize=3)
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="funasr", daemon=True)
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
            self._thread.join(timeout=15)

    def submit(self, job: TranscriptionJob) -> None:
        if self._stop.is_set():
            return
        if job.kind == "partial":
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

    @staticmethod
    def _model_source(root: Path, folder: str, alias: str) -> str:
        local = root / folder
        return str(local) if local.is_dir() else alias

    def _load_model(self):
        root = models_dir() / "funasr"
        cache = root / "cache"
        cache.mkdir(parents=True, exist_ok=True)
        # ModelScope reads this variable during import. Assign it before importing
        # FunASR so downloads stay inside the project's models directory.
        os.environ["MODELSCOPE_CACHE"] = str(cache)

        try:
            import torch
            from funasr import AutoModel
        except ImportError as exc:
            raise RuntimeError(
                "FunASR 尚未安装，请先运行 install-funasr.bat"
            ) from exc

        use_cuda = self.compute_preference != "cpu" and torch.cuda.is_available()
        if self.compute_preference == "cuda" and not use_cuda:
            self.on_status("PyTorch 未检测到可用的 CUDA，FunASR 将回退到 CPU")
        device = "cuda" if use_cuda else "cpu"
        model_source = self._model_source(root, "paraformer-zh", "paraformer-zh")
        punc_source = self._model_source(root, "ct-punc", "ct-punc")
        self.on_status(f"正在加载 FunASR Paraformer ({device})...")
        model = AutoModel(
            model=model_source,
            punc_model=punc_source,
            device=device,
            disable_update=True,
        )
        return model, device

    @staticmethod
    def _extract_text(result: Any) -> str:
        if isinstance(result, list) and result:
            item = result[0]
        else:
            item = result
        if isinstance(item, dict):
            return str(item.get("text", "")).strip()
        return str(item or "").strip()

    def _run(self) -> None:
        try:
            model, device = self._load_model()
            self.on_status(f"FunASR Paraformer 已就绪 ({device})")
            while True:
                try:
                    job = self._jobs.get(timeout=0.2)
                except queue.Empty:
                    if self._stop.is_set():
                        break
                    continue
                if job is None:
                    break
                kwargs: dict[str, Any] = {
                    "input": job.audio,
                    "batch_size_s": 60,
                }
                if self.hotwords:
                    kwargs["hotword"] = self.hotwords
                result = model.generate(**kwargs)
                self.on_result(
                    TranscriptionResult(
                        kind=job.kind,
                        utterance_id=job.utterance_id,
                        text=self._extract_text(result),
                        language="zh",
                        audio_seconds=job.audio_seconds,
                    )
                )
        except Exception as exc:
            logger.exception("FunASR transcription failed")
            self.on_error(str(exc))
