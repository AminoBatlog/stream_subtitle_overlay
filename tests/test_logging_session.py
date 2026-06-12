import json

from subtitle_overlay.logging_session import SessionLogger


def test_session_logger_writes_txt_and_jsonl(tmp_path):
    logger = SessionLogger("Test Device", root=tmp_path)
    logger.write("你好 world", "zh", 1.25)
    logger.close()

    assert "你好 world" in logger.txt_path.read_text(encoding="utf-8")
    record = json.loads(logger.jsonl_path.read_text(encoding="utf-8"))
    assert record["device"] == "Test Device"
    assert record["language"] == "zh"
    assert record["audio_seconds"] == 1.25

