import os
import sys
from types import SimpleNamespace

from subtitle_overlay import funasr_transcriber


def make_worker():
    return funasr_transcriber.FunASRTranscriber(
        "cpu",
        "OpenAI OBS",
        lambda result: None,
        lambda status: None,
        lambda error: None,
    )


def test_local_funasr_models_are_preferred(tmp_path, monkeypatch):
    root = tmp_path / "funasr"
    (root / "paraformer-zh").mkdir(parents=True)
    (root / "ct-punc").mkdir()
    calls = []

    class FakeAutoModel:
        def __init__(self, **kwargs):
            calls.append(kwargs)

    monkeypatch.setattr(funasr_transcriber, "models_dir", lambda: tmp_path)
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: False)))
    monkeypatch.setitem(sys.modules, "funasr", SimpleNamespace(AutoModel=FakeAutoModel))

    _, device = make_worker()._load_model()

    assert device == "cpu"
    assert calls[0]["model"] == str(root / "paraformer-zh")
    assert calls[0]["punc_model"] == str(root / "ct-punc")
    assert os.environ["MODELSCOPE_CACHE"] == str(root / "cache")


def test_cuda_preference_falls_back_to_cpu(tmp_path, monkeypatch):
    calls = []
    statuses = []

    class FakeAutoModel:
        def __init__(self, **kwargs):
            calls.append(kwargs)

    monkeypatch.setattr(funasr_transcriber, "models_dir", lambda: tmp_path)
    monkeypatch.setitem(
        sys.modules,
        "torch",
        SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: False)),
    )
    monkeypatch.setitem(sys.modules, "funasr", SimpleNamespace(AutoModel=FakeAutoModel))
    worker = funasr_transcriber.FunASRTranscriber(
        "cuda",
        "",
        lambda result: None,
        statuses.append,
        lambda error: None,
    )

    _, device = worker._load_model()

    assert device == "cpu"
    assert calls[0]["device"] == "cpu"
    assert any("回退到 CPU" in status for status in statuses)


def test_modelscope_cache_overrides_existing_value(tmp_path, monkeypatch):
    class FakeAutoModel:
        def __init__(self, **kwargs):
            pass

    monkeypatch.setattr(funasr_transcriber, "models_dir", lambda: tmp_path)
    monkeypatch.setenv("MODELSCOPE_CACHE", "D:/old-cache")
    monkeypatch.setitem(
        sys.modules,
        "torch",
        SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: False)),
    )
    monkeypatch.setitem(sys.modules, "funasr", SimpleNamespace(AutoModel=FakeAutoModel))

    make_worker()._load_model()

    assert os.environ["MODELSCOPE_CACHE"] == str(tmp_path / "funasr" / "cache")


def test_extracts_text_from_funasr_result():
    assert make_worker()._extract_text([{"text": " 你好世界 "}]) == "你好世界"
    assert make_worker()._extract_text([]) == ""
