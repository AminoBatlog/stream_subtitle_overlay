import json
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from subtitle_overlay.aliyun_transcriber import AliyunRealtimeTranscriber


def make_transcriber(appkey="app-test", token="token-test"):
    results = []
    worker = AliyunRealtimeTranscriber(
        appkey,
        token,
        16000,
        700,
        results.append,
        lambda status: None,
        lambda error: None,
    )
    return worker, results


def test_appkey_and_token_are_required():
    worker, _ = make_transcriber("", "")

    with pytest.raises(RuntimeError, match="Appkey 和 Token"):
        worker.start()


def test_start_command_uses_nls_protocol():
    worker, _ = make_transcriber()

    command = json.loads(
        worker._command(
            "StartTranscription",
            {"format": "pcm", "sample_rate": 16000},
        )
    )

    assert command["header"]["appkey"] == "app-test"
    assert command["header"]["namespace"] == "SpeechTranscriber"
    assert command["header"]["name"] == "StartTranscription"
    assert command["payload"] == {"format": "pcm", "sample_rate": 16000}


def test_audio_is_sent_as_binary_int16_pcm(monkeypatch):
    worker, _ = make_transcriber()
    frames = []

    class FakeSocket:
        def send(self, data, opcode=None):
            frames.append((data, opcode))

    monkeypatch.setitem(
        sys.modules,
        "websocket",
        SimpleNamespace(ABNF=SimpleNamespace(OPCODE_BINARY=2)),
    )
    worker._socket = FakeSocket()

    worker.submit_audio(np.array([-1.0, 0.0, 1.0], dtype=np.float32))

    assert np.frombuffer(frames[0][0], dtype="<i2").tolist() == [-32767, 0, 32767]
    assert frames[0][1] == 2


def test_stop_is_idempotent():
    worker, _ = make_transcriber()
    worker.stop()
    worker.stop()

    assert worker._stopped is True


def test_send_error_is_only_reported_once(monkeypatch):
    errors = []
    worker = AliyunRealtimeTranscriber(
        "app-test",
        "token-test",
        16000,
        700,
        lambda result: None,
        lambda status: None,
        errors.append,
    )
    worker._socket = SimpleNamespace(
        send=lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("closed"))
    )
    monkeypatch.setitem(
        sys.modules,
        "websocket",
        SimpleNamespace(ABNF=SimpleNamespace(OPCODE_BINARY=2)),
    )

    worker.submit_audio(np.zeros(1600, dtype=np.float32))
    worker.submit_audio(np.zeros(1600, dtype=np.float32))

    assert errors == ["阿里云智能语音交互失败: 发送 NLS 音频失败: closed"]


def test_nls_events_map_to_partial_and_final_results():
    worker, results = make_transcriber()

    worker._handle_event(
        {
            "header": {"name": "TranscriptionResultChanged"},
            "payload": {"index": 1, "time": 500, "result": "你好"},
        }
    )
    worker._handle_event(
        {
            "header": {"name": "SentenceEnd"},
            "payload": {"index": 1, "time": 900, "result": "你好世界。"},
        }
    )

    assert [(item.kind, item.utterance_id, item.text) for item in results] == [
        ("partial", 1, "你好"),
        ("final", 1, "你好世界。"),
    ]
