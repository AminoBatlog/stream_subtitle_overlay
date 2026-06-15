from subtitle_overlay.config import AppSettings, SettingsStore


def test_settings_round_trip(tmp_path):
    path = tmp_path / "settings.json"
    store = SettingsStore(path)
    value = AppSettings(model_size="medium", silence_ms=900)
    store.update(value)

    loaded = SettingsStore(path).get()
    assert loaded.model_size == "medium"
    assert loaded.silence_ms == 900
    assert loaded.style.max_lines == 4


def test_invalid_settings_fall_back_to_defaults(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("not json", encoding="utf-8")
    assert SettingsStore(path).get() == AppSettings()


def test_recognition_defaults_favor_accuracy_and_simplified_chinese():
    settings = AppSettings()
    assert settings.recognition_engine == "whisper"
    assert settings.aliyun_nls_appkey == ""
    assert settings.aliyun_nls_token == ""
    assert settings.recognition_quality == "accurate"
    assert settings.language_hint == "auto"
    assert settings.chinese_script == "simplified"
    assert settings.audio_gain_db == 0
    assert settings.style.caption_hold_seconds == 5
    assert settings.style.caption_fade_ms == 800
    assert settings.sensitive_filter_enabled is True
    assert settings.sensitive_words == []


def test_logging_settings_are_persisted(tmp_path):
    path = tmp_path / "settings.json"
    store = SettingsStore(path)
    value = AppSettings(logging_enabled=False, log_directory="D:/CaptionLogs")
    store.update(value)

    loaded = SettingsStore(path).get()
    assert loaded.logging_enabled is False
    assert loaded.log_directory == "D:/CaptionLogs"


def test_bubble_style_is_persisted(tmp_path):
    path = tmp_path / "settings.json"
    store = SettingsStore(path)
    value = AppSettings()
    value.style.bubble_enabled = True
    value.style.bubble_corner = "top-right"
    value.style.bubble_tail_size = 32
    value.style.bubble_border_color = "#ff00aa"
    value.style.bubble_border_width = 4
    value.style.caption_hold_seconds = 3.5
    value.style.caption_fade_ms = 1200
    store.update(value)

    loaded = SettingsStore(path).get()
    assert loaded.style.bubble_enabled is True
    assert loaded.style.bubble_corner == "top-right"
    assert loaded.style.bubble_tail_size == 32
    assert loaded.style.bubble_border_color == "#ff00aa"
    assert loaded.style.bubble_border_width == 4
    assert loaded.style.caption_hold_seconds == 3.5
    assert loaded.style.caption_fade_ms == 1200
