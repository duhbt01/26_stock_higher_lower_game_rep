"""종목 카드 안의 차트를 만들고 그린다.

수익률 모드: '시작 대비 변화(%)' 선 차트
변동성 모드: 날마다 '전날 대비 변화(%)' 막대 차트(상승 빨강, 하락 파랑)
Altair 차트 구성, 두 차트의 세로축 맞추기, 숨김 카드의 흐린 자리 표시 차트,
듣기 단계에서 차트를 조금씩 그리는 연출을 이 파일이 맡는다. 카드 배치와 글자는 ui.py가 맡는다.
"""

import time

import altair as alt
import pandas as pd
import streamlit as st
from streamlit.delta_generator import DeltaGenerator   # st.empty() 같은 '화면 자리'의 자료형

from game_logic import MODE_RETURN, calculate_daily_returns, calculate_return_path

CHART_HEIGHT = 150         # 카드 안 차트 높이(px)
# 듣기 단계에서 며칠씩 늘려 그릴지. 1이면 하루씩(로컬에서 부드러움 확인).
# 배포 환경에서 뚝뚝 끊기면 2~3으로 늘려 그리는 횟수를 줄인다.
CHART_DRAW_STEP_DAYS = 1
RISE_COLOR = "#e03131"     # 상승 막대: 빨강(한국 증권 앱 관례)
FALL_COLOR = "#1c7ed6"     # 하락 막대: 파랑
FLAT_COLOR = "#868e96"     # 보합(전날과 같음) 막대: 회색(카드 글자 색 규칙과 같음)

# 숨김 카드에 흐리게 보여줄 자리 표시용 곡선(%). 실제 종목 데이터가 아니다.
# 숨긴 종목의 실제 데이터를 흐리게 그리면 대략의 방향이 힌트가 되므로, 모든 숨김 카드에 이 곡선을 쓴다.
# 변동성 모드에서는 이 곡선의 날마다 차이를 가짜 막대로 쓴다.
PLACEHOLDER_PATH_VALUES = [0, 2, 1, 4, 3, 6, 4, 2, 3, 1, -1, 0, -2, -1, 1, 3, 2, 4, 5, 3, 4]


def get_direction(percent: float) -> str:
    """하루 변화율(%)의 방향을 '상승', '하락', '보합' 중 하나로 돌려준다. 막대 색을 정하는 데 쓴다."""
    if percent > 0:
        return "상승"
    if percent < 0:
        return "하락"
    return "보합"


def to_percent_path(prices: pd.Series) -> pd.Series:
    """종가를 '첫날 대비 변화(%)' 경로로 바꾼다. 수익률 모드 차트에 쓴다."""
    return calculate_return_path(prices) * 100


def to_daily_percents(prices: pd.Series) -> pd.Series:
    """종가를 날마다 '전날 대비 변화(%)'로 바꾼다(둘째 날부터). 변동성 모드 차트에 쓴다."""
    return calculate_daily_returns(prices) * 100


def to_chart_values(game_mode: str, prices: pd.Series) -> pd.Series:
    """게임 모드에 맞게 차트에 그릴 값(%)을 만든다."""
    if game_mode == MODE_RETURN:
        return to_percent_path(prices)
    return to_daily_percents(prices)


def calculate_shared_y_range(value_series: list[pd.Series]) -> tuple[float, float]:
    """여러 차트에 함께 쓸 세로축 범위(%)를 정한다.

    모든 값의 가장 낮은 값과 가장 높은 값을 포함하고(0%도 항상 포함), 위아래로 여유를 둔다.
    같은 범위를 두 카드에 쓰면 차트 모양만 보고도 크기를 비교할 수 있다.
    """
    lowest = 0.0
    highest = 0.0
    for values in value_series:
        lowest = min(lowest, float(values.min()))
        highest = max(highest, float(values.max()))
    padding = max((highest - lowest) * 0.1, 1.0)
    return lowest - padding, highest + padding


def get_result_y_range(game_mode: str, left_result: dict, right_result: dict) -> tuple[float, float]:
    """결과 화면의 두 차트에 함께 쓸 세로축 범위. 듣기 단계에서 그릴 때도 같은 축을 써서 공개 때 튀지 않게 한다."""
    return calculate_shared_y_range([
        to_chart_values(game_mode, left_result["prices"]),
        to_chart_values(game_mode, right_result["prices"]),
    ])


def make_chart_data(values: pd.Series) -> pd.DataFrame:
    """차트에 넣을 표(날짜, 변화율)를 만든다. 거래소 현지 날짜를 그대로 보여주기 위해 시간대 정보를 뗀다."""
    dates = values.index
    if dates.tz is not None:
        dates = dates.tz_localize(None)   # 브라우저 시간대로 날짜가 바뀌지 않게
    return pd.DataFrame({"날짜": dates, "변화율": values.values})


def build_return_chart(
    percent_path: pd.Series, y_range: tuple[float, float], visible_days: int | None = None,
) -> alt.Chart:
    """수익률 모드: '시작 대비 변화(%)' 선 차트를 만든다. y_range로 세로축 범위를 정해 여러 차트의 축을 맞춘다.

    visible_days: 처음 며칠까지만 선을 그릴지(None이면 전체). 선을 조금씩 그리는 연출에 쓴다.
    가로축은 항상 기간 전체로 고정해, 선이 왼쪽에서 오른쪽으로 늘어나는 것처럼 보이게 한다.
    """
    chart_data = make_chart_data(percent_path)
    date_domain = [chart_data["날짜"].iloc[0].isoformat(), chart_data["날짜"].iloc[-1].isoformat()]
    if visible_days is not None:
        chart_data = chart_data.iloc[:visible_days]

    chart = alt.Chart(chart_data).mark_line().encode(
        x=alt.X("날짜:T", title=None, axis=alt.Axis(format="%m-%d"), scale=alt.Scale(domain=date_domain)),
        y=alt.Y(
            "변화율:Q",
            title="시작 대비",
            scale=alt.Scale(domain=list(y_range)),
            axis=alt.Axis(labelExpr="datum.value + '%'"),   # 세로축 숫자 뒤에 % 표시
        ),
        tooltip=[
            alt.Tooltip("날짜:T", format="%Y-%m-%d"),
            alt.Tooltip("변화율:Q", format="+.2f", title="시작 대비(%)"),
        ],
    )
    return chart.interactive()   # 휠 확대·끌어서 이동


def build_daily_change_chart(
    daily_percents: pd.Series, y_range: tuple[float, float], visible_days: int | None = None,
) -> alt.Chart:
    """변동성 모드: 날마다 '전날 대비 변화(%)' 막대 차트를 만든다. 상승은 빨강, 하락은 파랑, 보합은 회색.

    막대가 위아래로 길고 들쭉날쭉할수록 변동성이 크다. 가로축은 날짜 글자(순서형)로 두고 전체 날짜를 미리 정해,
    visible_days로 앞쪽 막대만 그려도 축이 바뀌지 않게 한다.
    """
    chart_data = make_chart_data(daily_percents)
    chart_data["날짜표시"] = chart_data["날짜"].dt.strftime("%m-%d")
    chart_data["방향"] = chart_data["변화율"].apply(get_direction)
    all_labels = list(chart_data["날짜표시"])
    if visible_days is not None:
        chart_data = chart_data.iloc[:visible_days]

    chart = alt.Chart(chart_data).mark_bar().encode(
        x=alt.X(
            "날짜표시:O", title=None, scale=alt.Scale(domain=all_labels),
            axis=alt.Axis(labelAngle=0, values=all_labels[::4]),   # 날짜 글자는 4일마다만 써서 겹치지 않게
        ),
        y=alt.Y(
            "변화율:Q",
            title="전날 대비",
            scale=alt.Scale(domain=list(y_range)),
            axis=alt.Axis(labelExpr="datum.value + '%'"),
        ),
        # 방향 글자마다 색을 정해 준다. legend=None: 색 설명 상자는 그리지 않는다.
        color=alt.Color(
            "방향:N", legend=None,
            scale=alt.Scale(domain=["상승", "하락", "보합"], range=[RISE_COLOR, FALL_COLOR, FLAT_COLOR]),
        ),
        tooltip=[
            alt.Tooltip("날짜:T", format="%Y-%m-%d"),
            alt.Tooltip("변화율:Q", format="+.2f", title="전날 대비(%)"),
        ],
    )
    return chart


def build_mode_chart(
    game_mode: str, values: pd.Series, y_range: tuple[float, float], visible_days: int | None = None,
) -> alt.Chart:
    """게임 모드에 맞는 차트(수익률: 선, 변동성: 막대)를 만든다.

    차트 배경은 투명하게 한다. Streamlit은 차트 배경을 테마의 페이지 바탕색(회청색)으로 칠해,
    흰 카드 안에 회색 상자가 하나 더 있는 것처럼 보이기 때문이다.
    """
    if game_mode == MODE_RETURN:
        chart = build_return_chart(values, y_range, visible_days)
    else:
        chart = build_daily_change_chart(values, y_range, visible_days)
    return chart.configure(background="transparent")


def show_mode_chart(game_mode: str, prices: pd.Series, y_range: tuple[float, float] | None = None) -> None:
    """공개 카드에 게임 모드에 맞는 차트를 그린다.

    수익률 모드는 가격 대신 '첫날 대비 몇 %'를 그린다. 0% 선이 시작점이라 움직인 크기가 잘 보이고 통화 차이도 없다.
    y_range: 세로축 범위(%). None이면 이 종목 범위로 정한다.
    """
    values = to_chart_values(game_mode, prices)
    if y_range is None:
        y_range = calculate_shared_y_range([values])
    st.altair_chart(build_mode_chart(game_mode, values, y_range), height=CHART_HEIGHT)


def show_placeholder_chart(key: str, game_mode: str) -> None:
    """숨김 카드에 흐린 자리 표시 차트를 그린다. key는 CSS가 이 차트만 흐리게 하도록 붙이는 이름이다."""
    dates = pd.bdate_range("2026-01-05", periods=len(PLACEHOLDER_PATH_VALUES))   # 평일 날짜(모양용)
    placeholder_values = pd.Series(PLACEHOLDER_PATH_VALUES, index=dates, dtype=float)
    if game_mode != MODE_RETURN:
        placeholder_values = placeholder_values.diff().dropna()   # 가짜 곡선의 날마다 차이를 가짜 막대로
    with st.container(key=key):
        y_range = calculate_shared_y_range([placeholder_values])
        st.altair_chart(build_mode_chart(game_mode, placeholder_values, y_range), height=CHART_HEIGHT)


def draw_chart_gradually(
    chart_slot: DeltaGenerator, game_mode: str, prices: pd.Series, y_range: tuple[float, float], seconds: float,
) -> None:
    """차트 자리에 차트를 왼쪽부터 조금씩 그린다. seconds 동안 고르게 나눠 그리며, 이 함수가 그만큼 시간을 쓴다.

    효과음과 같은 시간 동안 그리면, 소리가 오르내릴 때 선(막대)도 같이 오르내리는 것처럼 보인다.
    chart_slot: 그릴 자리(st.empty). 같은 자리에 차트를 계속 바꿔 그린다.
    """
    values = to_chart_values(game_mode, prices)
    day_counts = list(range(1, len(values) + 1, CHART_DRAW_STEP_DAYS))
    if day_counts[-1] != len(values):   # 마지막 날까지 꼭 그린다
        day_counts.append(len(values))

    started_at = time.time()
    frame_seconds = seconds / len(day_counts)
    for frame_number, day_count in enumerate(day_counts):
        chart = build_mode_chart(game_mode, values, y_range, visible_days=day_count)
        chart_slot.altair_chart(chart, height=CHART_HEIGHT)
        # 시작 시각 기준으로 다음 장면 시각까지 기다린다. 그리는 데 시간이 걸려도 전체 길이가 밀리지 않는다.
        wait_seconds = started_at + (frame_number + 1) * frame_seconds - time.time()
        if wait_seconds > 0:
            time.sleep(wait_seconds)
