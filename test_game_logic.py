"""game_logic.py의 게임 규칙을 확인하는 테스트.

실행: python test_game_logic.py
(pytest를 설치했다면 `pytest`로도 실행된다. 함수 이름이 test_로 시작하면 pytest가 찾아 실행한다.)
네트워크나 Streamlit 없이 규칙만 확인하므로 언제든 빠르게 돌릴 수 있다.
"""

import pandas as pd

from game_logic import (
    HIGHER,
    LOWER,
    MODE_RETURN,
    MODE_VOLATILITY,
    calculate_daily_returns,
    calculate_daily_volatility,
    calculate_mode_value,
    calculate_period_return,
    calculate_return_path,
    judge_higher_lower,
    make_pair,
    pick_next_challenger,
)

TICKERS = ["A", "B", "C", "D", "E"]


def test_period_return_keeps_sign() -> None:
    """상승은 양수, 하락은 음수 수익률이 나온다."""
    assert round(calculate_period_return(pd.Series([100.0, 90.0, 122.0])), 4) == 0.22
    assert round(calculate_period_return(pd.Series([100.0, 63.0])), 4) == -0.37


def test_period_return_rejects_bad_prices() -> None:
    """가격이 2개 미만이거나 첫 가격이 0 이하이면 ValueError가 난다."""
    for bad_prices in [pd.Series([100.0]), pd.Series([0.0, 10.0])]:
        try:
            calculate_period_return(bad_prices)
        except ValueError:
            continue
        raise AssertionError(f"ValueError가 나야 함: {list(bad_prices)}")


def test_return_path_starts_at_zero_and_ends_at_period_return() -> None:
    """수익률 경로는 0에서 시작하고, 마지막 값이 기간 수익률과 같다."""
    prices = pd.Series([100.0, 90.0, 122.0])
    path = calculate_return_path(prices)
    assert [round(value, 4) for value in path] == [0.0, -0.1, 0.22]
    assert path.iloc[-1] == calculate_period_return(prices)


def test_judge_compares_absolute_size() -> None:
    """부호와 상관없이 크기만 비교한다. 같으면 무승부(None)."""
    assert judge_higher_lower(0.22, -0.37) == HIGHER     # 오른쪽 -37%가 더 크게 움직임
    assert judge_higher_lower(-0.37, 0.22) == LOWER
    assert judge_higher_lower(0.10, -0.10) is None        # 동률
    assert judge_higher_lower(0.12341, 0.12344) == HIGHER  # 반올림 전 값으로 판정


def test_daily_returns_skip_first_day() -> None:
    """하루 수익률은 둘째 날부터 전날 대비 변화율이다."""
    daily_returns = calculate_daily_returns(pd.Series([100.0, 110.0, 99.0]))
    assert [round(value, 4) for value in daily_returns] == [0.1, -0.1]


def test_daily_volatility() -> None:
    """변동성은 하루 수익률의 표준편차다. 매일 같은 비율로 오르면 수익률은 커도 변동성은 0이다."""
    assert round(calculate_daily_volatility(pd.Series([100.0, 110.0, 99.0])), 4) == 0.1414
    assert round(calculate_daily_volatility(pd.Series([100.0, 110.0, 121.0])), 10) == 0
    try:
        calculate_daily_volatility(pd.Series([100.0, 110.0]))
    except ValueError:
        pass
    else:
        raise AssertionError("가격이 3개 미만이면 ValueError가 나야 함")


def test_mode_value_follows_mode() -> None:
    """모드에 맞는 값을 계산한다. 출렁였지만 제자리면 수익률은 0, 변동성은 크다."""
    prices = pd.Series([100.0, 120.0, 90.0, 100.0])
    assert round(calculate_mode_value(MODE_RETURN, prices), 10) == 0
    assert calculate_mode_value(MODE_VOLATILITY, prices) > 0.1
    assert calculate_mode_value(MODE_VOLATILITY, prices) == calculate_daily_volatility(prices)


def test_make_pair_ignores_order() -> None:
    """A-B와 B-A는 같은 대진이다."""
    assert make_pair("B", "A") == make_pair("A", "B") == ("A", "B")


def test_challenger_prefers_unseen_tickers() -> None:
    """이번 판에 아직 안 나온 종목이 있으면, 이미 나온 종목(수익률을 아는 종목)은 오른쪽에 오지 않는다."""
    seen_tickers = {"A", "B", "C"}
    for _ in range(100):
        challenger, is_new_cycle = pick_next_challenger("A", TICKERS, set(), seen_tickers)
        assert challenger in ("D", "E")
        assert not is_new_cycle


def test_chained_game_shows_every_ticker_before_repeating() -> None:
    """연쇄 진행에서 모든 종목이 한 번씩 나오기 전에는 같은 종목이 오른쪽에 다시 오지 않는다."""
    left = "A"
    seen_tickers = {"A"}
    used_pairs = set()
    for _ in range(len(TICKERS) - 1):
        challenger, _is_new_cycle = pick_next_challenger(left, TICKERS, used_pairs, seen_tickers)
        assert challenger not in seen_tickers
        seen_tickers.add(challenger)
        used_pairs.add(make_pair(left, challenger))
        left = challenger
    assert seen_tickers == set(TICKERS)


def test_after_all_seen_avoids_used_pairs_then_new_cycle() -> None:
    """모든 종목이 나온 뒤에는 왼쪽과 붙은 적 없는 상대를 고르고, 그것도 없으면 새 순환이다."""
    all_seen = set(TICKERS)
    used_pairs = set()
    seen_challengers = []
    for _ in range(len(TICKERS) - 1):
        challenger, is_new_cycle = pick_next_challenger("A", TICKERS, used_pairs, all_seen)
        assert not is_new_cycle
        assert challenger != "A"
        assert challenger not in seen_challengers
        seen_challengers.append(challenger)
        used_pairs.add(make_pair("A", challenger))

    _challenger, is_new_cycle = pick_next_challenger("A", TICKERS, used_pairs, all_seen)
    assert is_new_cycle


def test_challenger_skips_excluded_and_handles_too_few() -> None:
    """후보 목록에 없는(제외된) 종목은 나오지 않고, 상대가 없으면 None이다."""
    for _ in range(50):
        challenger, _is_new_cycle = pick_next_challenger("A", ["A", "B", "C"], set(), set())
        assert challenger in ("B", "C")
    assert pick_next_challenger("A", ["A"], set(), set()) is None


if __name__ == "__main__":
    test_functions = [
        test_period_return_keeps_sign,
        test_period_return_rejects_bad_prices,
        test_return_path_starts_at_zero_and_ends_at_period_return,
        test_judge_compares_absolute_size,
        test_daily_returns_skip_first_day,
        test_daily_volatility,
        test_mode_value_follows_mode,
        test_make_pair_ignores_order,
        test_challenger_prefers_unseen_tickers,
        test_chained_game_shows_every_ticker_before_repeating,
        test_after_all_seen_avoids_used_pairs_then_new_cycle,
        test_challenger_skips_excluded_and_handles_too_few,
    ]
    for test_function in test_functions:
        test_function()
        print(f"통과: {test_function.__name__}")
    print(f"모든 테스트 통과 ({len(test_functions)}개)")
