from fastapi.testclient import TestClient

from subtitle_overlay.config import SettingsStore
from subtitle_overlay.events import EventBus
from subtitle_overlay.web import create_app


class FakeSession:
    def __init__(self):
        self.running = False

    def state(self):
        return {"running": self.running, "stopping": False, "status": "运行中" if self.running else "已停止"}

    def start(self):
        self.running = True
        return self.state()

    def stop(self):
        self.running = False
        return self.state()


def test_settings_and_session_api(tmp_path, monkeypatch):
    monkeypatch.setattr("subtitle_overlay.web.list_audio_devices", lambda: [])
    settings = SettingsStore(tmp_path / "settings.json")
    app = create_app(settings, EventBus(), FakeSession())

    with TestClient(app) as client:
        assert client.get("/settings").status_code == 200
        assert client.get("/overlay").status_code == 200
        assert client.get("/api/devices").json() == []
        assert client.post("/api/session/start").json()["running"] is True
        assert client.post("/api/session/stop").json()["running"] is False

        payload = client.get("/api/settings").json()
        payload["style"]["max_lines"] = 7
        payload["recognition_engine"] = "funasr"
        payload["sensitive_words"] = ["测试", "test"]
        response = client.put("/api/settings", json=payload)
        assert response.status_code == 200
        assert response.json()["style"]["max_lines"] == 7
        assert response.json()["recognition_engine"] == "funasr"
        assert response.json()["sensitive_words"] == ["测试", "test"]

        with client.websocket_connect("/ws/overlay") as socket:
            event = socket.receive_json()
            assert event["type"] == "init"
            assert event["settings"]["style"]["max_lines"] == 7


def test_settings_api_persists_aliyun_credentials(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    app = create_app(settings=store)
    with TestClient(app) as client:
        payload = client.get("/api/settings").json()
        payload["recognition_engine"] = "aliyun"
        payload["aliyun_nls_appkey"] = "app-test"
        payload["aliyun_nls_token"] = "token-test"
        response = client.put("/api/settings", json=payload)

        assert response.status_code == 200
        assert response.json()["aliyun_nls_appkey"] == "app-test"
        assert response.json()["aliyun_nls_token"] == "token-test"


def test_invalid_settings_returns_structured_validation_error(tmp_path):
    app = create_app(SettingsStore(tmp_path / "settings.json"), EventBus(), FakeSession())

    with TestClient(app) as client:
        payload = client.get("/api/settings").json()
        payload["style"]["max_lines"] = 0
        response = client.put("/api/settings", json=payload)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][-1] == "max_lines"


def test_log_directory_picker_returns_selected_path(tmp_path, monkeypatch):
    selected = str(tmp_path / "caption-logs")
    monkeypatch.setattr("subtitle_overlay.web.select_directory", lambda current: selected)
    app = create_app(SettingsStore(tmp_path / "settings.json"), EventBus(), FakeSession())

    with TestClient(app) as client:
        response = client.post("/api/dialog/select-log-directory")

    assert response.status_code == 200
    assert response.json() == {"path": selected}
