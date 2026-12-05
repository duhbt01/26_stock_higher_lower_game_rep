"""종목의 가격 흐름을 게임 모드에 맞는 소리(파형 효과음)로 바꾸고, 결과 알림음을 만든다.

수익률 모드: 첫날 대비 수익률이 오르면 음이 높아지고, 내리면 낮아진다(1%당 반음).
변동성 모드: 날마다의 하루 변화율만큼 음이 위아래로 튄다(1%당 2반음).
날짜 사이의 음높이를 이어 붙여, 차트를 따라 미끄러지듯 오르내리는 소리를 만든다.
화면이나 게임 규칙과 섞지 않고, WAV 파일 바이트만 돌려준다.
"""

import io
import wave

import numpy as np
import pandas as pd

from game_logic import (
    MODE_RETURN, OUTCOME_CORRECT, OUTCOME_DRAW, OUTCOME_WRONG, calculate_daily_returns, calculate_return_path,
)

SAMPLE_RATE = 22050          # 1초에 소리 값을 몇 개 쓰는지 (클수록 정밀, 이 정도면 효과음에 충분)
SOUND_SECONDS = 1.5          # 소리 길이(초). 결과 공개 전에 이만큼 듣는다(길면 지루하다는 의견으로 2.4 → 1.5).
BASE_FREQUENCY = 294.0       # 수익률 0%일 때의 음 높이(Hz, '레' 음). 220Hz는 큰 하락 구간이 노트북 스피커에서 안 들렸다.
MAX_SEMITONES = 18           # 음이 오르내리는 한계(반음). ±18반음 = ±1.5옥타브 → 가장 낮은 음 약 104Hz
SEMITONES_PER_DAILY_PERCENT = 2   # 변동성 모드: 하루 변화 1%당 반음 수(하루 변화는 작아서 수익률 모드보다 넓힌다)
HARMONIC_WEIGHTS = [1, 0.5, 0.33, 0.25, 0.2]   # 기본음과 2·3·4·5배 음(배음)의 세기: 따뜻한 음색
FADE_SECONDS = 0.05          # 시작·끝에서 소리를 서서히 키우고 줄이는 시간('딱' 소리 방지)
VOLUME = 0.3                 # 최대 음량 대비 비율(0~1)

# 결과 공개 때 알림음: 정답은 올라가는 두 음, 오답은 내려가는 두 음, 무승부는 같은 음 두 번(Hz)
OUTCOME_NOTES = {
    OUTCOME_CORRECT: [523.25, 783.99],   # 도(C5) → 솔(G5)
    OUTCOME_WRONG: [311.13, 207.65],     # 미♭(E♭4) → 라♭(A♭3)
    OUTCOME_DRAW: [392.0, 392.0],        # 솔(G4) 두 번
}
NOTE_SECONDS = 0.16          # 알림음 한 음의 길이(초)
NOTE_FADE_SECONDS = 0.02     # 알림음은 짧아서 페이드도 짧게


def percent_to_frequency(percent_path: np.ndarray, semitones_per_percent: float = 1) -> np.ndarray:
    """수익률(%)을 음 높이(Hz)로 바꾼다. 1%당 semitones_per_percent반음이며, ±MAX_SEMITONES에서 자른다.

    반음 하나 오르면 주파수가 2의 12제곱근배가 된다(12반음 = 한 옥타브 = 2배).
    """
    semitones = np.clip(percent_path * semitones_per_percent, -MAX_SEMITONES, MAX_SEMITONES)
    return BASE_FREQUENCY * 2 ** (semitones / 12)


def make_return_wave(close_prices: pd.Series) -> np.ndarray:
    """수익률 모드: 첫날 대비 수익률 흐름을 -VOLUME~VOLUME 사이 값의 파형(소리 값 배열)으로 만든다."""
    percent_path = calculate_return_path(close_prices).to_numpy() * 100
    return make_glide_wave(percent_to_frequency(percent_path))


def make_daily_change_wave(close_prices: pd.Series) -> np.ndarray:
    """변동성 모드: 날마다의 하루 변화율을 음 높이로 바꿔 이어 붙인 파형을 만든다.

    0%(기준음)에서 시작해, 매일 그날의 변화율만큼 음이 위아래로 튄다. 출렁임이 크면 음이 크게 오르내리고,
    작으면 거의 한 음으로 들린다. 하루 변화는 보통 몇 %라서 1%당 SEMITONES_PER_DAILY_PERCENT반음으로 넓힌다.
    """
    daily_percents = calculate_daily_returns(close_prices).to_numpy() * 100
    percent_path = np.concatenate([[0.0], daily_percents])   # 첫날은 기준음
    return make_glide_wave(percent_to_frequency(percent_path, SEMITONES_PER_DAILY_PERCENT))


def make_glide_wave(day_frequencies: np.ndarray) -> np.ndarray:
    """날짜별 음 높이(Hz)를 SOUND_SECONDS 길이의 미끄러지는 소리로 만든다."""
    # 날짜별 음 높이를 소리 길이 전체에 고르게 펼치고, 날짜 사이는 직선으로 이어 준다(글라이드).
    sample_count = int(SAMPLE_RATE * SOUND_SECONDS)
    day_positions = np.linspace(0, sample_count - 1, len(day_frequencies))
    frequencies = np.interp(np.arange(sample_count), day_positions, day_frequencies)

    # 음 높이가 계속 바뀌므로 sin(2π·f·t)를 그대로 쓸 수 없다.
    # 대신 '지금까지 돈 각도(위상)'를 한 칸씩 누적해(cumsum) 끊김 없는 파형을 만든다.
    phase = 2 * np.pi * np.cumsum(frequencies) / SAMPLE_RATE
    return apply_fade(make_warm_tone(phase), FADE_SECONDS) * VOLUME


def make_warm_tone(phase: np.ndarray) -> np.ndarray:
    """위상(돈 각도) 배열로 -1~1 사이의 따뜻한 음색 파형을 만든다.

    기본음에 배음을 섞는다. 낮은 음도 작은 스피커에서 들리게 해 준다.
    """
    tone = np.zeros(len(phase))
    for harmonic_number, weight in enumerate(HARMONIC_WEIGHTS, start=1):
        tone += weight * np.sin(harmonic_number * phase)
    return tone / sum(HARMONIC_WEIGHTS)   # 가장 커도 1을 넘지 않게


def apply_fade(tone: np.ndarray, fade_seconds: float) -> np.ndarray:
    """파형의 시작과 끝을 fade_seconds 동안 서서히 키우고 줄인다('딱' 소리 방지)."""
    envelope = np.ones(len(tone))
    fade_length = int(SAMPLE_RATE * fade_seconds)
    envelope[:fade_length] = np.linspace(0, 1, fade_length)
    envelope[-fade_length:] = np.linspace(1, 0, fade_length)
    return tone * envelope


def make_outcome_wave(outcome: str) -> np.ndarray:
    """정답·오답·무승부 알림음 파형. OUTCOME_NOTES의 음을 차례로 짧게 낸다."""
    sample_count = int(SAMPLE_RATE * NOTE_SECONDS)
    times = np.arange(sample_count) / SAMPLE_RATE   # 각 소리 값의 시각(초)
    notes = []
    for frequency in OUTCOME_NOTES[outcome]:
        phase = 2 * np.pi * frequency * times        # 음 높이가 고정이라 sin(2π·f·t)를 그대로 쓴다
        notes.append(apply_fade(make_warm_tone(phase), NOTE_FADE_SECONDS))
    return np.concatenate(notes) * VOLUME


def wave_to_wav_bytes(wave_values: np.ndarray) -> bytes:
    """파형 배열을 WAV 파일 바이트로 바꾼다.

    st.audio에 배열을 그대로 주면 Streamlit이 음량을 최대로 키우므로, 정한 음량을 지키려고 직접 바꾼다.
    """
    pcm = (wave_values * 32767).astype(np.int16)   # WAV의 16비트 정수 범위(-32768~32767)로 변환
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        wav_file.setnchannels(1)      # 모노
        wav_file.setsampwidth(2)      # 16비트 = 2바이트
        wav_file.setframerate(SAMPLE_RATE)
        wav_file.writeframes(pcm.tobytes())
    return buffer.getvalue()


def make_silence() -> bytes:
    """0.1초짜리 무음 WAV 바이트. 화면이 오디오 플레이어를 미리 준비해 두는 데 쓴다."""
    return wave_to_wav_bytes(np.zeros(int(SAMPLE_RATE * 0.1)))


def make_mode_sound(game_mode: str, close_prices: pd.Series) -> bytes:
    """게임 모드에 맞는 파형 효과음 WAV 바이트를 만든다. 화면에서는 st.audio로 재생한다.

    수익률 모드: 첫날 대비 수익률 흐름 / 변동성 모드: 날마다의 하루 변화율
    """
    if game_mode == MODE_RETURN:
        return wave_to_wav_bytes(make_return_wave(close_prices))
    return wave_to_wav_bytes(make_daily_change_wave(close_prices))


def make_outcome_sound(outcome: str) -> bytes:
    """결과(OUTCOME_CORRECT / OUTCOME_WRONG / OUTCOME_DRAW) 알림음 WAV 바이트를 만든다."""
    return wave_to_wav_bytes(make_outcome_wave(outcome))
