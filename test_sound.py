"""sound.py의 음 높이 규칙과 WAV 만들기를 확인하는 테스트.

실행: python test_sound.py   (pytest로도 실행 가능)
네트워크 없이 가짜 가격으로 확인한다.
"""

import io
import wave

import numpy as np
import pandas as pd

from sound import (
    BASE_FREQUENCY, MAX_SEMITONES, SAMPLE_RATE, SOUND_SECONDS, VOLUME,
    make_return_sound, make_return_wave, percent_to_frequency,
)

SAMPLE_PRICES = pd.Series([100.0, 105.0, 95.0, 112.0])


def test_one_percent_is_one_semitone() -> None:
    """0%는 기준음, +12%는 한 옥타브 위(2배), -12%는 한 옥타브 아래(절반)다."""
    frequencies = percent_to_frequency(np.array([0.0, 12.0, -12.0]))
    assert np.allclose(frequencies, [BASE_FREQUENCY, BASE_FREQUENCY * 2, BASE_FREQUENCY / 2])


def test_pitch_is_limited() -> None:
    """±MAX_SEMITONES%를 넘는 움직임은 그 높이에서 자른다."""
    frequencies = percent_to_frequency(np.array([50.0, -50.0]))
    limit_ratio = 2 ** (MAX_SEMITONES / 12)
    assert np.allclose(frequencies, [BASE_FREQUENCY * limit_ratio, BASE_FREQUENCY / limit_ratio])


def test_wave_length_and_volume() -> None:
    """소리 길이는 거래일 수와 상관없이 같고, 정한 음량을 넘지 않는다."""
    wave_values = make_return_wave(SAMPLE_PRICES)
    assert len(wave_values) == int(SAMPLE_RATE * SOUND_SECONDS)
    assert np.max(np.abs(wave_values)) <= VOLUME


def test_sound_is_valid_wav() -> None:
    """만든 바이트를 WAV 파일로 다시 열 수 있다."""
    with wave.open(io.BytesIO(make_return_sound(SAMPLE_PRICES)), "rb") as wav_file:
        assert wav_file.getframerate() == SAMPLE_RATE
        assert wav_file.getnchannels() == 1
        assert wav_file.getnframes() == int(SAMPLE_RATE * SOUND_SECONDS)


if __name__ == "__main__":
    test_functions = [
        test_one_percent_is_one_semitone,
        test_pitch_is_limited,
        test_wave_length_and_volume,
        test_sound_is_valid_wav,
    ]
    for test_function in test_functions:
        test_function()
        print(f"통과: {test_function.__name__}")
    print(f"모든 테스트 통과 ({len(test_functions)}개)")
