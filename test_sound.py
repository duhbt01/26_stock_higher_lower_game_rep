"""sound.py의 음 높이 규칙, 알림음, WAV 만들기를 확인하는 테스트.

실행: python test_sound.py   (pytest로도 실행 가능)
네트워크 없이 가짜 가격으로 확인한다.
"""

import io
import wave

import numpy as np
import pandas as pd

from game_logic import MODE_RETURN, MODE_VOLATILITY
from sound import (
    BASE_FREQUENCY, MAX_SEMITONES, NOTE_SECONDS, OUTCOME_NOTES, SAMPLE_RATE, SEMITONES_PER_DAILY_PERCENT,
    SOUND_SECONDS, VOLUME, make_daily_change_wave, make_mode_sound, make_outcome_sound, make_outcome_wave,
    make_return_wave, percent_to_frequency,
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


def test_daily_change_scale_and_wave() -> None:
    """변동성 모드는 하루 변화 1%당 SEMITONES_PER_DAILY_PERCENT반음이고, 파형 길이·음량 규칙은 같다."""
    frequencies = percent_to_frequency(np.array([6.0]), SEMITONES_PER_DAILY_PERCENT)
    assert np.allclose(frequencies, [BASE_FREQUENCY * 2 ** (6 * SEMITONES_PER_DAILY_PERCENT / 12)])
    wave_values = make_daily_change_wave(SAMPLE_PRICES)
    assert len(wave_values) == int(SAMPLE_RATE * SOUND_SECONDS)
    assert np.max(np.abs(wave_values)) <= VOLUME


def test_sound_is_valid_wav() -> None:
    """두 모드 모두 만든 바이트를 WAV 파일로 다시 열 수 있다."""
    for game_mode in (MODE_RETURN, MODE_VOLATILITY):
        with wave.open(io.BytesIO(make_mode_sound(game_mode, SAMPLE_PRICES)), "rb") as wav_file:
            assert wav_file.getframerate() == SAMPLE_RATE
            assert wav_file.getnchannels() == 1
            assert wav_file.getnframes() == int(SAMPLE_RATE * SOUND_SECONDS)


def test_outcome_sounds() -> None:
    """정답·오답·무승부 알림음은 정한 음 개수만큼의 길이이고, 정한 음량을 넘지 않는다."""
    for outcome, notes in OUTCOME_NOTES.items():
        wave_values = make_outcome_wave(outcome)
        assert len(wave_values) == len(notes) * int(SAMPLE_RATE * NOTE_SECONDS)
        assert np.max(np.abs(wave_values)) <= VOLUME
        with wave.open(io.BytesIO(make_outcome_sound(outcome)), "rb") as wav_file:
            assert wav_file.getnframes() == len(wave_values)


if __name__ == "__main__":
    test_functions = [
        test_one_percent_is_one_semitone,
        test_pitch_is_limited,
        test_wave_length_and_volume,
        test_daily_change_scale_and_wave,
        test_sound_is_valid_wav,
        test_outcome_sounds,
    ]
    for test_function in test_functions:
        test_function()
        print(f"통과: {test_function.__name__}")
    print(f"모든 테스트 통과 ({len(test_functions)}개)")
