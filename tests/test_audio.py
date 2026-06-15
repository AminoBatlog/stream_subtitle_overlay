import numpy as np
import warnings
from types import SimpleNamespace

from subtitle_overlay import audio
from subtitle_overlay.audio import AudioCapture


def test_mono_converts_stereo_float_audio():
    stereo = np.array([[1.0, -1.0], [0.5, 0.5]], dtype=np.float32)
    mono = AudioCapture._mono(stereo)
    assert mono.dtype == np.float32
    assert mono.tolist() == [0.0, 0.5]


def test_gain_db_increases_amplitude_and_clips_safely():
    samples = np.array([0.1, -0.25, 0.8], dtype=np.float32)
    gained = AudioCapture._apply_gain(samples, 6.0206)

    assert np.allclose(gained, [0.2, -0.5, 1.0], atol=0.001)
    assert gained.dtype == np.float32


def test_zero_gain_returns_unchanged_audio():
    samples = np.array([0.1, -0.2], dtype=np.float32)
    assert AudioCapture._apply_gain(samples, 0) is samples


def test_capture_uses_larger_buffer_and_suppresses_discontinuity_warning(monkeypatch):
    recorder_options = {}

    class SoundcardRuntimeWarning(RuntimeWarning):
        pass

    class FakeRecorder:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def record(self, numframes):
            warnings.warn(
                "data discontinuity in recording", SoundcardRuntimeWarning
            )
            capture._stop.set()
            return np.zeros((numframes, 1), dtype=np.float32)

    class FakeMicrophone:
        def recorder(self, **kwargs):
            recorder_options.update(kwargs)
            return FakeRecorder()

    capture = AudioCapture(
        None,
        "microphone",
        16000,
        0,
        700,
        700,
        lambda *args: None,
        lambda *args: None,
        lambda error: None,
    )
    monkeypatch.setattr(
        audio, "resolve_recorder", lambda *args: (FakeMicrophone(), "Test")
    )
    monkeypatch.setattr(
        audio,
        "_soundcard",
        lambda: SimpleNamespace(SoundcardRuntimeWarning=SoundcardRuntimeWarning),
    )

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        capture._run()

    assert recorder_options == {"samplerate": 16000, "blocksize": 6400}
    assert not caught
