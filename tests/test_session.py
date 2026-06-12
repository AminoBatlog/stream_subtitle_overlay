from subtitle_overlay.config import AppSettings, SettingsStore
from subtitle_overlay.events import EventBus
from subtitle_overlay.session import SessionController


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
