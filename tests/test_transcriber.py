from subtitle_overlay import transcriber


def test_local_model_folder_is_preferred(tmp_path, monkeypatch):
    local_model = tmp_path / "small"
    local_model.mkdir()
    calls = []

    class FakeModel:
        def __init__(self, source, **kwargs):
            calls.append((source, kwargs))

    monkeypatch.setattr(transcriber, "models_dir", lambda: tmp_path)
    monkeypatch.setitem(__import__("sys").modules, "faster_whisper", type("M", (), {"WhisperModel": FakeModel}))
    worker = transcriber.WhisperTranscriber(
        "small",
        "cpu",
        "accurate",
        "auto",
        "simplified",
        "",
        lambda result: None,
        lambda status: None,
        lambda error: None,
    )

    _, device = worker._load_model()

    assert device == "cpu"
    assert calls[0][0] == str(local_model)


def test_chinese_text_is_converted_to_simplified():
    worker = transcriber.WhisperTranscriber(
        "small",
        "cpu",
        "accurate",
        "zh",
        "simplified",
        "",
        lambda result: None,
        lambda status: None,
        lambda error: None,
    )

    assert worker._normalize_text("這是一個繁體中文測試", "zh") == "这是一个繁体中文测试"
    assert worker._normalize_text("これはテストです", "ja") == "これはテストです"


def test_pathological_repetition_is_collapsed():
    clean = transcriber.WhisperTranscriber._remove_pathological_repetition
    assert clean("好好好好好好好好") == "好好"
    assert clean("谢谢谢谢谢谢谢谢谢谢") == "谢谢"
    assert clean("今天的天气很好") == "今天的天气很好"


def test_unreliable_silent_or_compressed_segment_is_rejected():
    class Segment:
        no_speech_prob = 0.9
        avg_logprob = -1.2
        compression_ratio = 1.0

    assert not transcriber.WhisperTranscriber._segment_is_reliable(Segment())
