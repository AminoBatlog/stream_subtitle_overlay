import pytest

from subtitle_overlay.config import AppSettings, SettingsStore
from subtitle_overlay.events import EventBus
from subtitle_overlay.session import SessionController
from subtitle_overlay.transcriber import TranscriptionResult


class FakeCapture:
    device_name = "Test Device"

    def __init__(self, *args, **kwargs):
        pass

    def start(self):
        pass

    def stop(self):
        pass


class FakeTranscriber:
    def __init__(self, *args, **kwargs):
        pass

    def start(self):
        pass

    def stop(self):
        pass


def test_disabled_logging_does_not_create_log_directory(tmp_path, monkeypatch):
    settings = SettingsStore(tmp_path / "settings.json")
    log_root = tmp_path / "logs-disabled"
    settings.update(AppSettings(logging_enabled=False, log_directory=str(log_root)))
    monkeypatch.setattr("subtitle_overlay.session.resolve_recorder", lambda *args: (object(), "Test Device"))
    monkeypatch.setattr("subtitle_overlay.session.AudioCapture", FakeCapture)
    monkeypatch.setattr("subtitle_overlay.session.WhisperTranscriber", FakeTranscriber)
    controller = SessionController(settings, EventBus())

    controller.start()
    controller.stop()

    assert not log_root.exists()


def test_caption_events_are_filtered_but_logs_keep_original(tmp_path, monkeypatch):
    settings = SettingsStore(tmp_path / "settings.json")
    settings.update(
        AppSettings(
            sensitive_filter_enabled=True,
            sensitive_words=["敏感词", "bad"],
            log_directory=str(tmp_path / "logs"),
        )
    )
    monkeypatch.setattr("subtitle_overlay.session.resolve_recorder", lambda *args: (object(), "Test Device"))
    monkeypatch.setattr("subtitle_overlay.session.AudioCapture", FakeCapture)
    monkeypatch.setattr("subtitle_overlay.session.WhisperTranscriber", FakeTranscriber)
    controller = SessionController(settings, EventBus())
    events = []
    monkeypatch.setattr(controller, "_publish", events.append)

    controller.start()
    controller._on_result(
        TranscriptionResult(
            kind="final",
            utterance_id=1,
            text="这是敏感词 and BAD",
            language="zh",
            audio_seconds=1.0,
        )
    )
    controller.stop()

    caption = [event for event in events if event.get("type") == "caption"][0]
    assert caption["text"] == "这是*** and ***"
    log_text = "\n".join(path.read_text(encoding="utf-8") for path in (tmp_path / "logs").rglob("*.txt"))
    assert "这是敏感词 and BAD" in log_text


def test_sensitive_filter_refreshes_without_restarting_session(tmp_path, monkeypatch):
    settings = SettingsStore(tmp_path / "settings.json")
    settings.update(
        AppSettings(
            sensitive_filter_enabled=True,
            sensitive_words=["旧词"],
            logging_enabled=False,
        )
    )
    monkeypatch.setattr("subtitle_overlay.session.resolve_recorder", lambda *args: (object(), "Test Device"))
    monkeypatch.setattr("subtitle_overlay.session.AudioCapture", FakeCapture)
    monkeypatch.setattr("subtitle_overlay.session.WhisperTranscriber", FakeTranscriber)
    controller = SessionController(settings, EventBus())
    events = []
    monkeypatch.setattr(controller, "_publish", events.append)

    controller.start()
    settings.update(AppSettings(sensitive_filter_enabled=True, sensitive_words=["新词"]))
    controller.refresh_sensitive_filter()
    controller._on_result(
        TranscriptionResult(
            kind="partial",
            utterance_id=1,
            text="旧词 新词",
            language="zh",
            audio_seconds=1.0,
        )
    )
    controller.stop()

    caption = [event for event in events if event.get("type") == "caption"][0]
    assert caption["text"] == "旧词 **"


def test_funasr_engine_is_selected(tmp_path, monkeypatch):
    settings = SettingsStore(tmp_path / "settings.json")
    settings.update(AppSettings(recognition_engine="funasr", logging_enabled=False))
    monkeypatch.setattr("subtitle_overlay.session.resolve_recorder", lambda *args: (object(), "Test Device"))
    monkeypatch.setattr("subtitle_overlay.session.AudioCapture", FakeCapture)
    monkeypatch.setattr("subtitle_overlay.funasr_transcriber.FunASRTranscriber", FakeTranscriber)
    controller = SessionController(settings, EventBus())

    controller.start()

    assert isinstance(controller._transcriber, FakeTranscriber)
    controller.stop()


def test_aliyun_engine_uses_streaming_audio(tmp_path, monkeypatch):
    settings = SettingsStore(tmp_path / "settings.json")
    settings.update(
        AppSettings(
            recognition_engine="aliyun",
            aliyun_nls_appkey="app-test",
            aliyun_nls_token="token-test",
            logging_enabled=False,
        )
    )
    capture_args = {}

    class InspectCapture(FakeCapture):
        def __init__(self, *args, **kwargs):
            capture_args["args"] = args

    monkeypatch.setattr(
        "subtitle_overlay.session.resolve_recorder",
        lambda *args: (object(), "Test Device"),
    )
    monkeypatch.setattr("subtitle_overlay.session.AudioCapture", InspectCapture)
    monkeypatch.setattr(
        "subtitle_overlay.aliyun_transcriber.AliyunRealtimeTranscriber",
        FakeTranscriber,
    )
    controller = SessionController(settings, EventBus())

    controller.start()

    assert isinstance(controller._transcriber, FakeTranscriber)
    assert capture_args["args"][-1] is True
    controller.stop()


def test_session_cleanup_survives_transcriber_stop_error(tmp_path, monkeypatch):
    settings = SettingsStore(tmp_path / "settings.json")
    settings.update(AppSettings(logging_enabled=False))

    class FailingStopTranscriber(FakeTranscriber):
        def stop(self):
            raise RuntimeError("already stopped")

    monkeypatch.setattr(
        "subtitle_overlay.session.resolve_recorder",
        lambda *args: (object(), "Test Device"),
    )
    monkeypatch.setattr("subtitle_overlay.session.AudioCapture", FakeCapture)
    monkeypatch.setattr(
        "subtitle_overlay.session.WhisperTranscriber", FailingStopTranscriber
    )
    controller = SessionController(settings, EventBus())
    controller.start()

    with pytest.raises(RuntimeError, match="already stopped"):
        controller.stop()

    assert controller.state() == {
        "running": False,
        "stopping": False,
        "status": "已停止",
    }


def test_error_status_is_preserved_after_automatic_stop(tmp_path, monkeypatch):
    settings = SettingsStore(tmp_path / "settings.json")
    settings.update(AppSettings(logging_enabled=False))
    monkeypatch.setattr(
        "subtitle_overlay.session.resolve_recorder",
        lambda *args: (object(), "Test Device"),
    )
    monkeypatch.setattr("subtitle_overlay.session.AudioCapture", FakeCapture)
    monkeypatch.setattr("subtitle_overlay.session.WhisperTranscriber", FakeTranscriber)
    controller = SessionController(settings, EventBus())
    controller.start()
    controller._on_error("连接断开")

    for _ in range(100):
        if not controller.state()["running"]:
            break
        import time

        time.sleep(0.01)

    assert controller.state()["status"] == "错误: 连接断开"
