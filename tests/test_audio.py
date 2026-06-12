import numpy as np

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
