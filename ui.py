"""Streamlit 화면 표시 함수.

받은 데이터를 화면에 그리고, 버튼이 눌렸는지만 돌려준다.
게임 상태(session_state)를 바꾸는 일은 app.py가 맡는다.
"""

import time
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from game_logic import HIGHER, LOWER, calculate_return_path
from stock_universe import PRICE_FORMATS

# 결과·선택 값을 화면에 보일 문구로 바꾸는 표
OUTCOME_LABELS = {"correct": "정답", "wrong": "오답", "draw": "무승부"}
CHOICE_LABELS = {HIGHER: "▲ Higher", LOWER: "▼ Lower"}

# 결과 아이콘: app.py가 있는 폴더 기준 images 폴더 (어느 위치에서 실행해도 찾을 수 있게)
IMAGES_DIR = Path(__file__).parent / "images"
OUTCOME_ICONS = {
    "correct": IMAGES_DIR / "check-icon.png",
    "wrong": IMAGES_DIR / "cross.png",
    "draw": IMAGES_DIR / "tie.png",
}

CHART_HEIGHT = 150         # 카드 안 차트 높이(px)
# 듣기 단계에서 선을 며칠씩 늘려 그릴지. 1이면 하루씩(로컬에서 부드러움 확인).
# 배포 환경에서 선이 뚝뚝 끊기면 2~3으로 늘려 그리는 횟수를 줄인다.
CHART_DRAW_STEP_DAYS = 1
ICON_WIDTH = 64            # 가운데 결과 아이콘 크기(px)
COLUMN_RATIO = [5, 1, 5]   # 왼쪽 카드 : 가운데 칸 : 오른쪽 카드

# 숨김 카드에 흐리게 보여줄 자리 표시용 곡선(%). 실제 종목 데이터가 아니다.
# 숨긴 종목의 실제 데이터를 흐리게 그리면 대략의 방향이 힌트가 되므로, 모든 숨김 카드에 이 곡선을 쓴다.
PLACEHOLDER_PATH_VALUES = [0, 2, 1, 4, 3, 6, 4, 2, 3, 1, -1, 0, -2, -1, 1, 3, 2, 4, 5, 3, 4]

# 화면에 더하는 CSS
# 1) 자리 표시 차트를 흐리게 하고, 마우스 동작(확대·값 표시)을 막는다.
# 2) 효과음 플레이어(와 미리 준비용 플레이어)는 소리만 내고 화면에는 보이지 않게 한다.
# 3) 종목 카드(key가 card_로 시작)의 최소 높이. 숨김·공개 카드의 크기를 비슷하게 맞춘다.
#    높이를 고정하면 창 너비에 따라 글자가 줄바꿈될 때 카드 안에 스크롤이 생겨서,
#    '최소' 높이만 정하고 내용이 더 많으면 카드가 늘어나게 했다.
CUSTOM_CSS = """
<style>
[class*="st-key-placeholder_chart"] {
    filter: blur(4px);
    pointer-events: none;
}
.st-key-sound_player, .st-key-sound_preload {
    display: none;
}
[class*="st-key-card_"] {
    min-height: 430px;   /* 공개 카드의 실제 높이(약 425px, 창 너비 1100~1366px에서 측정)에 맞춘다 */
}
</style>
"""


def apply_custom_css() -> None:
    """앱 전체에 쓰는 CSS를 한 번 넣는다."""
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


def show_sound_toggle(sound_enabled: bool) -> bool:
    """효과음 켜기/끄기 스위치를 그린다(시작 화면 전용). 스위치의 현재 값을 돌려준다.

    sound_enabled: 지금까지 저장된 설정. 시작 화면에 다시 돌아왔을 때 이 값으로 스위치를 보여준다.
    Streamlit은 화면에 그려지지 않은 위젯의 값을 지우므로, 돌려준 값은 app.py가 세션 상태에 따로 저장한다.
    """
    return st.toggle(
        "🔊 효과음 (결과 공개 전에 오른쪽 종목의 한 달 움직임을 소리로 들려줍니다)",
        value=sound_enabled, key="sound_toggle",
    )


def play_sound(sound_bytes: bytes) -> None:
    """효과음(WAV 바이트)을 자동 재생한다. 플레이어는 CSS로 숨긴다.

    브라우저는 사용자가 누르지 않은 소리를 막지만, 직전에 Higher/Lower 버튼을 눌렀으므로 대개 허용된다.
    """
    with st.container(key="sound_player"):
        st.audio(sound_bytes, format="audio/wav", autoplay=True)


def colorize(text: str, change: float) -> str:
    """글자에 오르내림 색을 입힌다(Streamlit 마크다운 색 문법). 한국 증권 앱 관례대로 상승 빨강, 하락 파랑, 변화 없음 회색."""
    if change > 0:
        color = "red"
    elif change < 0:
        color = "blue"
    else:
        color = "gray"
    return f":{color}[{text}]"


def preload_audio_player(silence_bytes: bytes) -> None:
    """무음 플레이어를 숨겨서 미리 그려 둔다(재생하지 않음).

    Streamlit 화면은 오디오 플레이어 코드를 처음 쓸 때 내려받는다. 듣기 단계에서 처음 내려받으면
    소리와 차트 그리기가 함께 늦어지므로(1라운드에서 자주 발생), 문제 화면에서 미리 준비해 둔다.
    """
    with st.container(key="sound_preload"):
        st.audio(silence_bytes, format="audio/wav")


def show_small_lines(lines: list[str]) -> None:
    """작은 글씨 여러 줄을 한 덩어리로 촘촘하게 쓴다.

    회색 캡션과 달리 기본 글자색이라, 이름표만 :gray[...]로 흐리게 할 수 있다.
    줄마다 st.markdown을 따로 부르면 줄 사이 간격이 커서 카드 밖으로 넘치므로, 한 번에 쓰고
    마크다운 줄바꿈(줄 끝 공백 두 칸 + 엔터)으로 나눈다.
    Streamlit은 $...$ 사이를 수식으로 바꿔 그리므로, 달러 기호 앞에 \\를 붙여 글자 그대로 보이게 한다.
    """
    small_lines = [f":small[{line}]" for line in lines]
    st.markdown("  \n".join(small_lines).replace("$", "\\$"))


def format_return(period_return: float) -> str:
    """수익률을 부호가 있는 퍼센트 문자열로 바꾼다. 예: 0.2234 → '+22.34%'"""
    return f"{period_return * 100:+.2f}%"


def format_price(price: float, market: str) -> str:
    """가격을 시장 통화에 맞는 문자열로 바꾼다. 예: (216.0, 미국) → '$216.00', (176300, 한국) → '176,300원'"""
    return PRICE_FORMATS[market].format(price)


def format_price_time(last_trade_time: pd.Timestamp | None, is_intraday: bool) -> str:
    """마지막 가격이 언제 기준인지 알려주는 짧은 문구를 만든다.

    '종가'라는 말은 쓰지 않는다. Yahoo가 알려주는 정규장 마감 시각이 실제와 다른 시장이 있어
    장중 가격을 종가로 잘못 부를 수 있기 때문이다(시행착오.md 9번).
    """
    if last_trade_time is None:
        return ""
    time_text = last_trade_time.strftime("%m-%d %H:%M")
    if is_intraday:
        return f"🔴 장중 {time_text}(현지) 지연 시세"
    return f"{time_text}(현지) 기준"


def to_percent_path(prices: pd.Series) -> pd.Series:
    """종가를 '첫날 대비 변화(%)' 경로로 바꾼다. 차트와 세로축 범위 계산에 쓴다."""
    return calculate_return_path(prices) * 100


def calculate_shared_y_range(percent_paths: list[pd.Series]) -> tuple[float, float]:
    """여러 차트에 함께 쓸 세로축 범위(%)를 정한다.

    모든 경로의 가장 낮은 값과 가장 높은 값을 포함하고(0% 시작점도 항상 포함), 위아래로 여유를 둔다.
    같은 범위를 두 카드에 쓰면 차트 모양만 보고도 움직임의 크기를 비교할 수 있다.
    """
    lowest = 0.0
    highest = 0.0
    for path in percent_paths:
        lowest = min(lowest, float(path.min()))
        highest = max(highest, float(path.max()))
    padding = max((highest - lowest) * 0.1, 1.0)
    return lowest - padding, highest + padding


def build_return_chart(
    percent_path: pd.Series, y_range: tuple[float, float], visible_days: int | None = None,
) -> alt.Chart:
    """'시작 대비 변화(%)' 선 차트를 만든다. y_range로 세로축 범위를 정해 여러 차트의 축을 맞춘다.

    visible_days: 처음 며칠까지만 선을 그릴지(None이면 전체). 선을 조금씩 그리는 연출에 쓴다.
    가로축은 항상 기간 전체로 고정해, 선이 왼쪽에서 오른쪽으로 늘어나는 것처럼 보이게 한다.
    """
    dates = percent_path.index
    if dates.tz is not None:
        # 거래소 현지 날짜를 그대로 보여주기 위해 시간대 정보를 뗀다(브라우저 시간대로 날짜가 바뀌지 않게).
        dates = dates.tz_localize(None)
    chart_data = pd.DataFrame({"날짜": dates, "변화율": percent_path.values})
    if visible_days is not None:
        chart_data = chart_data.iloc[:visible_days]
    date_domain = [dates[0].isoformat(), dates[-1].isoformat()]   # 가로축: 첫날 ~ 마지막 날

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


def show_placeholder_chart(key: str) -> None:
    """숨김 카드에 흐린 자리 표시 차트를 그린다. key는 CSS가 이 차트만 흐리게 하도록 붙이는 이름이다."""
    dates = pd.bdate_range("2026-01-05", periods=len(PLACEHOLDER_PATH_VALUES))   # 평일 날짜(모양용)
    placeholder_path = pd.Series(PLACEHOLDER_PATH_VALUES, index=dates, dtype=float)
    with st.container(key=key):
        chart = build_return_chart(placeholder_path, calculate_shared_y_range([placeholder_path]))
        st.altair_chart(chart, height=CHART_HEIGHT)


@st.dialog("게임 방법")
def show_rules_dialog() -> None:
    """'게임 방법' 안내창. 규칙과 계산 기준을 보여준다."""
    st.markdown(
        "- 오른쪽 종목이 왼쪽보다 **최근 1개월 동안 더 크게 움직였으면 ▲ Higher**, 덜 움직였으면 **▼ Lower**를 고르세요.\n"
        "- 오르든 내리든 **움직인 크기**(절대 수익률)만 비교합니다. +22%보다 -37%가 더 크게 움직인 것입니다.\n"
        "- 1라운드는 두 종목 모두 가려져 있습니다. 맞히면 오른쪽 종목이 왼쪽으로 옮겨지고(수익률 공개), "
        "오른쪽에 새 종목이 등장합니다. 한 판에서 오른쪽에는 처음 보는 종목이 나옵니다.\n"
        "- 틀리면 게임이 끝납니다. 크기가 같으면 무승부로 연승이 유지됩니다.\n"
        "- 수익률은 최근 1개월 조정 가격의 `마지막 가격 / 첫 가격 - 1`로 계산합니다."
    )


@st.dialog("종목 목록", width="large")
def show_stock_list_dialog(stocks: list[dict]) -> None:
    """'종목 목록' 안내창. 게임에 나오는 종목을 시장별 표로 보여준다."""
    markets = []
    for stock in stocks:
        if stock["market"] not in markets:
            markets.append(stock["market"])

    columns = st.columns(len(markets))
    for column, market in zip(columns, markets):
        rows = []
        for stock in stocks:
            if stock["market"] == market:
                rows.append({"기업": stock["name"], "ticker": stock["ticker"]})
        with column:
            st.markdown(f"**{market} ({len(rows)}개)**")
            st.table(pd.DataFrame(rows), hide_index=True)   # 보기만 하는 목록이라 단순한 표로 그린다


def show_start_screen(stocks: list[dict]) -> bool:
    """시작 화면을 그린다. 게임 시작 버튼을 눌렀으면 True를 돌려준다.

    stocks: '종목 목록' 안내창에 보여줄 후보 종목 목록
    """
    st.title("더 크게 움직인 주식은?")
    st.write("오른쪽 종목이 왼쪽 종목보다 **최근 1개월 동안 더 크게 움직였는지** 맞혀보세요.")

    start_column, rules_column, list_column = st.columns(3)
    with start_column:
        start_clicked = st.button("게임 시작", type="primary", width="stretch")
    with rules_column:
        if st.button("게임 방법", width="stretch"):
            show_rules_dialog()
    with list_column:
        if st.button("종목 목록", width="stretch"):
            show_stock_list_dialog(stocks)
    return start_clicked


def show_header():
    """윗줄에 연승 자리, 질문, '처음으로' 버튼을 그린다.

    연승 숫자는 이 함수가 그리지 않고 자리(st.empty)만 만든다. 듣기 단계에서는 이번 라운드 결과를
    반영하기 전 연승을 보여주다가, 공개할 때 새 연승으로 바꿔야 하기 때문이다(show_streak).
    반환값: (연승 자리, '처음으로'를 눌렀으면 True)
    """
    streak_column, question_column, home_column = st.columns([1, 4, 1], vertical_alignment="center")
    with streak_column:
        streak_slot = st.empty()
    with question_column:
        st.markdown(
            "오른쪽 종목은 왼쪽보다 최근 1개월 동안 **더 크게 움직였을까?** "
            "(상승·하락과 상관없이 크기만 비교)"
        )
    with home_column:
        with st.container(horizontal_alignment="right"):
            home_clicked = st.button("🏠 처음으로", key="go_home", width="content")
    return streak_slot, home_clicked


def show_streak(streak_slot, streak: int) -> None:
    """윗줄의 연승 자리에 연승을 큰 글씨로 쓴다. 같은 자리에 다시 부르면 숫자가 바뀐다."""
    streak_slot.markdown(f"### 🔥 연승 {streak}")


def show_card_title(stock: dict) -> None:
    """카드 1줄: 기업 이름 + ticker·시장"""
    with st.container(horizontal=True, vertical_alignment="bottom"):
        st.markdown(f"#### {stock['name']}", width="content")
        st.caption(f"{stock['ticker']} · {stock['market']} 시장", width="content")


def show_hidden_return() -> None:
    """숨김 카드 2줄: 수익률 자리에 물음표"""
    with st.container(horizontal=True, vertical_alignment="bottom"):
        st.markdown("### ❓", width="content")
        st.caption("수익률 비공개", width="content")


def show_choice_buttons(chosen: str | None = None) -> str | None:
    """Higher/Lower 버튼 두 개를 나란히 그린다. 누른 버튼의 값(HIGHER/LOWER)을, 안 눌렀으면 None을 돌려준다.

    chosen: 이미 고른 값. 주면 버튼을 누를 수 없게 하고, 고른 버튼 글자에 ✔를 붙인다(듣기 단계용).
        누를 수 없는 버튼은 Streamlit이 모두 같은 회색으로 그려 색으로는 구분되지 않기 때문이다.
    """
    clicked = None
    higher_column, lower_column = st.columns(2)
    for column, value in [(higher_column, HIGHER), (lower_column, LOWER)]:
        label = CHOICE_LABELS[value]
        if value == chosen:
            label = f"✔ {label}"
        with column:
            if st.button(label, key=f"choose_{value}", type="primary",
                         width="stretch", disabled=chosen is not None):
                clicked = value
    return clicked


def show_card(
    stock: dict, side: str, stage: str, revealed: dict | None,
    y_range: tuple[float, float] | None = None, with_buttons: bool = False,
) -> str | None:
    """종목 카드 하나를 테두리 상자로 그린다(최소 높이는 CSS가 정한다).

    side: "left" 또는 "right". 같은 화면의 두 카드를 구분하는 이름에 쓴다.
    stage: "question", "listening", "result" 중 하나. 카드 key(card_단계_방향)에 넣는다.
        결과 화면은 한 번 실행되는 동안 듣기 카드와 결과 카드를 차례로 그리는데, key가 같으면 오류가 나기 때문이다.
    revealed: 공개할 때 {"prices", "period_return", "last_trade_time", "is_intraday"}, 숨길 때 None
    y_range: 차트 세로축 범위(%). None이면 이 종목 범위로 정한다.
    with_buttons: 숨긴 카드 안에 Higher/Lower 버튼을 넣을지 여부
    반환값: 버튼으로 고른 값(HIGHER 또는 LOWER), 고르지 않았으면 None
    """
    choice = None
    with st.container(border=True, key=f"card_{stage}_{side}"):
        show_card_title(stock)

        if revealed is None:
            # 숨김 상태: 수익률 자리에 물음표, (오른쪽이면) 선택 버튼, 흐린 자리 표시 차트
            show_hidden_return()
            if with_buttons:
                choice = show_choice_buttons()
            show_placeholder_chart(key=f"placeholder_chart_{side}")
        else:
            prices = revealed["prices"]
            period_return = revealed["period_return"]
            market = stock["market"]

            # 2줄: 수익률(오르내림 색)
            st.markdown(f"### {colorize(format_return(period_return), period_return)}")

            # 3~5줄: 작은 글씨로 쓰되, 이름표(시작·최고·기간 등)만 회색으로 두고 값은 진한 굵은 글씨로 써서
            # 무엇이 중요한지 한눈에 보이게 한다. 가격은 차트와 같은 일별 가격 기준이다.
            first_price = format_price(prices.iloc[0], market)
            last_price = format_price(prices.iloc[-1], market)
            highest_price = format_price(prices.max(), market)
            lowest_price = format_price(prices.min(), market)
            price_change_line = f":gray[시작] **{first_price}** → :gray[마지막] **{last_price}**"
            price_range_line = f":gray[최고] **{highest_price}** · :gray[최저] **{lowest_price}**"

            # 기간: 시장마다 거래일이 달라 종목별로 표시한다.
            period_text = (
                f"📅 :gray[기간] **{prices.index[0].strftime('%m-%d')} ~ {prices.index[-1].strftime('%m-%d')}**"
                f" :gray[({len(prices)}거래일)]"
            )
            show_small_lines([price_change_line, price_range_line, period_text])

            # 차트: 가격 대신 '첫날 대비 몇 %'를 그린다. 0% 선이 시작점이라 움직인 크기가 잘 보이고 통화 차이도 없다.
            percent_path = to_percent_path(prices)
            if y_range is None:
                y_range = calculate_shared_y_range([percent_path])
            st.altair_chart(build_return_chart(percent_path, y_range), height=CHART_HEIGHT)

            # 차트 아래 오른쪽: 마지막 가격의 기준 시각(장중이면 '장중·지연 시세'). 보조 정보라 작게 뺀다.
            price_time_text = format_price_time(revealed["last_trade_time"], revealed["is_intraday"])
            if price_time_text:
                with st.container(horizontal_alignment="right"):
                    st.caption(price_time_text, width="content")
    return choice


def show_middle_vs() -> None:
    """선택 전 가운데 칸에 'VS'를 보여준다."""
    with st.container(horizontal_alignment="center"):
        st.subheader("VS", anchor=False, width="content")   # anchor=False: 제목 옆 링크 아이콘 자리를 없애 정확히 가운데 정렬


def show_middle_outcome(outcome: str, correct_choice: str | None) -> bool:
    """선택 후 가운데 칸에 결과 아이콘과 문구를 보여준다.

    오답이면 아이콘 아래에 '다시 하기' 버튼도 둔다. 버튼을 눌렀으면 True를 돌려준다.
    """
    if outcome == "wrong":
        caption = f"정답: {CHOICE_LABELS[correct_choice]}"
    else:
        caption = OUTCOME_LABELS[outcome]

    # 이 상자 안의 아이콘·문구·버튼을 가로 가운데에 놓는다.
    with st.container(horizontal_alignment="center"):
        st.image(OUTCOME_ICONS[outcome], width=ICON_WIDTH)
        st.caption(caption, width="content")
        if outcome == "wrong":
            return st.button("다시 하기", key="restart", type="primary", width="stretch")
        # 정답·무승부: 다음 종목 조회가 늦어져도 멈춘 화면으로 보이지 않게 안내한다.
        st.caption("곧 다음 라운드", width="content")   # 가운데 칸이 좁아 짧은 문구를 쓴다
    return False


def show_middle_listening() -> None:
    """듣기 단계에 가운데 칸에 '듣는 중'을 보여준다."""
    with st.container(horizontal_alignment="center"):
        st.subheader("🔊", anchor=False, width="content")
        st.caption("듣는 중…", width="content")


def show_question(left_stock: dict, left_result: dict | None, right_stock: dict) -> str | None:
    """문제 화면을 그린다. Higher/Lower 버튼은 오른쪽 카드 안에 있다.

    left_result: 왼쪽 카드를 공개할 때 show_card의 revealed와 같은 dict, 1라운드처럼 숨길 때 None
    반환값: 고른 값(HIGHER 또는 LOWER), 아직 고르지 않았으면 None
    """
    # 카드 줄을 상자 하나로 감싼다. 결과 화면(app.py의 render_result)도 st.empty() 상자 안에 카드 줄을 그리므로,
    # 깊이를 같게 해야 다음 화면이 이 화면의 요소를 같은 자리에서 덮어쓴다. 깊이가 다르면 듣는 동안
    # 이 화면의 VS·오른쪽 카드가 아래에 남아 보인다(Streamlit은 이전 화면 요소를 실행이 끝날 때 지운다).
    with st.container():
        left_column, middle_column, right_column = st.columns(COLUMN_RATIO, vertical_alignment="center")
        with left_column:
            show_card(left_stock, "left", "question", left_result)
        with middle_column:
            show_middle_vs()
        with right_column:
            choice = show_card(right_stock, "right", "question", None, with_buttons=True)
    return choice


def show_listening(left_stock: dict, left_result: dict | None, right_stock: dict, chosen: str):
    """듣기 화면을 그린다. 문제 화면과 같은 배치에서 가운데에 '듣는 중'이 뜬다.

    오른쪽 카드는 수익률을 아직 숨기고, 고른 버튼을 강조한 채(누를 수 없음) 차트 자리만 비워 둔다.
    그 자리에 draw_chart_gradually가 선을 그린다. 버튼까지 문제 화면과 같은 순서로 두는 이유는,
    문제 화면 요소가 같은 자리에서 덮어써져야 듣는 동안 흐린 차트 등이 남아 보이지 않기 때문이다.
    효과음이 끝나면 app.py가 이 화면 전체를 결과 화면으로 바꿔 그린다.
    left_result: show_question과 같다(1라운드면 None)
    chosen: 플레이어가 고른 값(HIGHER 또는 LOWER)
    반환값: 오른쪽 카드의 차트 자리(st.empty)
    """
    left_column, middle_column, right_column = st.columns(COLUMN_RATIO, vertical_alignment="center")
    with left_column:
        show_card(left_stock, "left", "listening", left_result)
    with middle_column:
        show_middle_listening()
    with right_column:
        with st.container(border=True, key="card_listening_right"):
            show_card_title(right_stock)
            show_hidden_return()
            show_choice_buttons(chosen=chosen)
            chart_slot = st.empty()
    return chart_slot


def draw_chart_gradually(chart_slot, prices: pd.Series, y_range: tuple[float, float], seconds: float) -> None:
    """차트 자리에 선을 왼쪽부터 조금씩 그린다. seconds 동안 고르게 나눠 그리며, 이 함수가 그만큼 시간을 쓴다.

    효과음과 같은 시간 동안 그리면, 소리가 오르내릴 때 선도 같이 오르내리는 것처럼 보인다.
    """
    percent_path = to_percent_path(prices)
    day_counts = list(range(1, len(percent_path) + 1, CHART_DRAW_STEP_DAYS))
    if day_counts[-1] != len(percent_path):   # 마지막 날까지 꼭 그린다
        day_counts.append(len(percent_path))

    started_at = time.time()
    frame_seconds = seconds / len(day_counts)
    for frame_number, day_count in enumerate(day_counts):
        chart_slot.altair_chart(build_return_chart(percent_path, y_range, visible_days=day_count), height=CHART_HEIGHT)
        # 시작 시각 기준으로 다음 장면 시각까지 기다린다. 그리는 데 시간이 걸려도 전체 길이가 밀리지 않는다.
        wait_seconds = started_at + (frame_number + 1) * frame_seconds - time.time()
        if wait_seconds > 0:
            time.sleep(wait_seconds)


def get_result_y_range(left_result: dict, right_result: dict) -> tuple[float, float]:
    """결과 화면의 두 차트에 함께 쓸 세로축 범위. 듣기 단계에서 선을 그릴 때도 같은 축을 써서 공개 때 튀지 않게 한다."""
    return calculate_shared_y_range([
        to_percent_path(left_result["prices"]),
        to_percent_path(right_result["prices"]),
    ])


def show_result(
    left_stock: dict, left_result: dict, right_stock: dict, right_result: dict,
    outcome: str, correct_choice: str | None,
) -> bool:
    """결과 화면을 그린다. 문제 화면과 같은 배치에서 카드만 공개 상태로 바뀌고, 가운데에 결과 아이콘이 뜬다.

    두 차트의 세로축 범위를 같게 맞춰, 차트 모양만 보고도 움직임의 크기를 비교할 수 있게 한다.
    반환값: 오답일 때 가운데의 '다시 하기' 버튼을 눌렀으면 True
    """
    shared_y_range = get_result_y_range(left_result, right_result)

    left_column, middle_column, right_column = st.columns(COLUMN_RATIO, vertical_alignment="center")
    with left_column:
        show_card(left_stock, "left", "result", left_result, y_range=shared_y_range)
    with middle_column:
        restart_clicked = show_middle_outcome(outcome, correct_choice)
    with right_column:
        show_card(right_stock, "right", "result", right_result, y_range=shared_y_range)
    return restart_clicked


def show_round_summary(round_history: list[dict]) -> None:
    """게임 오버 때 이번 판의 대진 요약 표를 보여준다."""
    st.markdown("**이번 판 대진 요약**")

    rows = []
    for record in round_history:
        rows.append({
            "라운드": record["round"],
            "왼쪽": record["left_name"],
            "왼쪽 수익률": format_return(record["left_return"]),
            "오른쪽": record["right_name"],
            "오른쪽 수익률": format_return(record["right_return"]),
            "내 선택": CHOICE_LABELS[record["choice"]],
            "결과": OUTCOME_LABELS[record["outcome"]],
        })
    st.dataframe(pd.DataFrame(rows), hide_index=True)


def show_data_error(message: str) -> bool:
    """데이터 문제 안내와 '다시 시도' 버튼을 그린다. 눌렀으면 True를 돌려준다."""
    st.warning(message)
    return st.button("다시 시도")


def show_footer() -> None:
    """데이터 출처와 투자 조언이 아니라는 안내를 보여준다."""
    st.divider()
    st.caption(
        "이 게임은 교육용이며 투자 조언이 아닙니다. 가격은 yfinance(Yahoo Finance 데이터를 가져오는 "
        "비공식 오픈소스 라이브러리)로 받은 조정 가격입니다. 장중에는 실시간이 아닌 지연 시세"
        "(미국 약 15분, 한국 약 20분)이며, 부정확할 수 있습니다."
    )
    st.caption(
        "아이콘: Ampeross(Qetto 2 Icons), Hopstarter(Button Icons, CC BY-NC-ND 4.0), "
        "Bootstrap Team(Bootstrap Icons, MIT) · Icon Archive 제공. 자세한 출처는 CREDITS.md 참고."
    )
