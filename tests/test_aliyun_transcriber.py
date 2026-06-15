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


def test_connection_bypasses_environment_proxy(monkeypatch):
    options = {}

    class FakeSocket:
        def send(self, data, opcode=None):
            pass

        def recv(self):
            return json.dumps(
                {
                    "header": {
                        "name": "TranscriptionStarted",
                        "status": 20000000,
                    }
                }
            )

        def settimeout(self, timeout):
            pass

    def create_connection(url, **kwargs):
        options.update(kwargs)
        return FakeSocket()

    monkeypatch.setitem(
        sys.modules,
        "websocket",
        SimpleNamespace(create_connection=create_connection),
    )
    worker, _ = make_transcriber()

    worker._connect()

    assert options["http_no_proxy"] == ["nls-gateway-cn-shanghai.aliyuncs.com"]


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
    worker._audio_queue.put_nowait(None)
    worker._send_loop()

    assert np.frombuffer(frames[0][0], dtype="<i2").tolist() == [-32767, 0, 32767]
    assert frames[0][1] == 2


def test_stop_is_idempotent():
    worker, _ = make_transcriber()
    worker.stop()
    worker.stop()

    assert worker._stopped is True


def test_reconnect_failure_is_only_reported_once(monkeypatch):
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
    monkeypatch.setattr(
        worker, "_connect", lambda: (_ for _ in ()).throw(RuntimeError("closed"))
    )
    monkeypatch.setattr("subtitle_overlay.aliyun_transcriber.time.sleep", lambda _: None)

    assert worker._reconnect("发送失败", worker._socket) is False
    assert worker._reconnect("再次失败", worker._socket) is False

    assert errors == ["阿里云智能语音交互失败: NLS 自动重连失败: closed"]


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


def test_reconnect_keeps_sentence_ids_unique(monkeypatch):
    worker, results = make_transcriber()
    old_socket = object()
    new_socket = object()
    worker._socket = old_socket
    worker._handle_event(
        {
            "header": {"name": "SentenceEnd"},
            "payload": {"index": 3, "time": 900, "result": "旧连接"},
        }
    )
    monkeypatch.setattr(worker, "_close_socket", lambda: setattr(worker, "_socket", None))
    monkeypatch.setattr(worker, "_connect", lambda: setattr(worker, "_socket", new_socket))

    assert worker._reconnect("test", old_socket) is True
    worker._handle_event(
        {
            "header": {"name": "SentenceEnd"},
            "payload": {"index": 1, "time": 1200, "result": "新连接"},
        }
    )

    assert [result.utterance_id for result in results] == [3, 4]


def test_reconnect_finalizes_interrupted_partial_sentence(monkeypatch):
    worker, results = make_transcriber()
    old_socket = object()
    worker._socket = old_socket
    worker._handle_event(
        {
            "header": {"name": "TranscriptionResultChanged"},
            "payload": {"index": 1, "time": 500, "result": "中断前的字幕"},
        }
    )
    monkeypatch.setattr(worker, "_close_socket", lambda: setattr(worker, "_socket", None))
    monkeypatch.setattr(worker, "_connect", lambda: setattr(worker, "_socket", object()))

    worker._reconnect("test", old_socket)

    assert [(result.kind, result.text) for result in results] == [
        ("partial", "中断前的字幕"),
        ("final", "中断前的字幕"),
    ]


def test_reconnect_logs_reason_without_credentials(monkeypatch, caplog):
    worker, _ = make_transcriber("secret-appkey", "secret-token")
    old_socket = object()
    worker._socket = old_socket
    monkeypatch.setattr(worker, "_close_socket", lambda: setattr(worker, "_socket", None))
    monkeypatch.setattr(
        worker, "_connect", lambda: (_ for _ in ()).throw(RuntimeError("network down"))
    )
    monkeypatch.setattr("subtitle_overlay.aliyun_transcriber.time.sleep", lambda _: None)

    with caplog.at_level("INFO", logger="subtitle_overlay.aliyun_transcriber"):
        worker._reconnect("remote close", old_socket)

    output = caplog.text
    assert "connection interrupted" in output
    assert "remote close" in output
    assert "connected=" in output
    assert "audio_sent=" in output
    assert "close_status=" in output
    assert "reconnect attempt 1/3" in output
    assert "secret-appkey" not in output
    assert "secret-token" not in output
