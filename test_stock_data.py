"""stock_data.py의 장중 판단 규칙(is_intraday)을 확인하는 테스트.

실행: python test_stock_data.py   (pytest로도 실행 가능)
네트워크 없이 시각 값만 넣어 확인한다.
"""

import pandas as pd

from stock_data import is_intraday

SEOUL = "Asia/Seoul"
SESSION_START = pd.Timestamp("2026-11-27 09:00", tz=SEOUL)
SESSION_END = pd.Timestamp("2026-11-27 15:00", tz=SEOUL)   # Yahoo가 알려주는 한국 정규장 마감 시각


def test_trade_during_session_is_intraday() -> None:
    """정규장 시간 안의 체결은 장중이다."""
    assert is_intraday(pd.Timestamp("2026-11-27 11:04", tz=SEOUL), SESSION_START, SESSION_END)


def test_trade_at_or_after_session_end_is_not_intraday() -> None:
    """마감 시각 이후 체결은 장중으로 보지 않는다."""
    assert not is_intraday(pd.Timestamp("2026-11-27 15:00", tz=SEOUL), SESSION_START, SESSION_END)
    assert not is_intraday(pd.Timestamp("2026-11-27 15:30", tz=SEOUL), SESSION_START, SESSION_END)


def test_yesterday_trade_before_open_is_not_intraday() -> None:
    """장 시작 전에는 마지막 체결이 전날 가격이므로 장중이 아니다."""
    assert not is_intraday(pd.Timestamp("2026-11-26 15:30", tz=SEOUL), SESSION_START, SESSION_END)


def test_missing_time_is_not_intraday() -> None:
    """시각 정보가 없으면 장중이라고 단정하지 않는다."""
    assert not is_intraday(None, SESSION_START, SESSION_END)
    assert not is_intraday(pd.Timestamp("2026-11-27 11:04", tz=SEOUL), None, SESSION_END)


if __name__ == "__main__":
    test_functions = [
        test_trade_during_session_is_intraday,
        test_trade_at_or_after_session_end_is_not_intraday,
        test_yesterday_trade_before_open_is_not_intraday,
        test_missing_time_is_not_intraday,
    ]
    for test_function in test_functions:
        test_function()
        print(f"통과: {test_function.__name__}")
    print(f"모든 테스트 통과 ({len(test_functions)}개)")
