"""Streamlit 화면 표시 함수.

받은 데이터를 화면에 그리고, 버튼이 눌렸는지만 돌려준다.
게임 상태(session_state)를 바꾸는 일은 app.py가 맡는다.
카드 안 차트를 만들고 그리는 일은 chart.py가 맡는다.
"""

import base64
from collections.abc import Callable
from pathlib import Path

import pandas as pd
import streamlit as st
from streamlit.delta_generator import DeltaGenerator   # st.empty() 같은 '화면 자리'의 자료형

import chart
from game_logic import (
    GAME_MODES, HIGHER, LOWER, MODE_RETURN, MODE_VOLATILITY, OUTCOME_CORRECT, OUTCOME_DRAW, OUTCOME_WRONG,
)
from stock_universe import PRICE_FORMATS

# 결과·선택 값을 화면에 보일 문구로 바꾸는 표
OUTCOME_LABELS = {OUTCOME_CORRECT: "정답", OUTCOME_WRONG: "오답", OUTCOME_DRAW: "무승부"}
CHOICE_LABELS = {HIGHER: "▲ Higher", LOWER: "▼ Lower"}

# 게임 모드별 문구. title·summary: 모드 고르기 버튼의 제목과 짧은 설명,
# value_name: 카드·요약 표에서 값의 이름, question: 게임 중 윗줄 질문
MODE_TEXTS = {
    MODE_RETURN: {
        "title": "📈 수익률 모드",
        "summary": "한 달 동안 더 크게 움직인 종목은?  \n오르든 내리든, 처음→마지막 변화의 크기",
        "value_name": "수익률",
        "question": "오른쪽 종목은 왼쪽보다 최근 1개월 동안 **더 크게 움직였을까?** (상승·하락과 상관없이 크기만 비교)",
    },
    MODE_VOLATILITY: {
        "title": "🌊 변동성 모드",
        "summary": "하루하루 더 크게 출렁인 종목은?  \n매일 오르내린 폭(일별 변동성)의 크기",
        "value_name": "변동성",
        "question": "오른쪽 종목은 왼쪽보다 최근 1개월 동안 **하루하루 더 크게 출렁였을까?** (일별 변동성 비교)",
    },
}

# 결과 아이콘: app.py가 있는 폴더 기준 images 폴더 (어느 위치에서 실행해도 찾을 수 있게)
IMAGES_DIR = Path(__file__).parent / "images"
OUTCOME_ICONS = {
    OUTCOME_CORRECT: IMAGES_DIR / "check-icon.png",
    OUTCOME_WRONG: IMAGES_DIR / "cross.png",
    OUTCOME_DRAW: IMAGES_DIR / "tie.png",
}

# 시작 화면 배너 사진. 원본(images/banner, 약 1.5MB)을 가로 1600px JPEG(약 60KB)로 줄인 것이다.
BANNER_IMAGE = IMAGES_DIR / "start_banner.jpg"
# 국기 이모지는 Windows에서 'US', 'KR' 글자로 보여서 쓰지 않는다.
BANNER_TAGS = ["미국 · 한국 대표 기업", "최근 1개월", "📈 수익률 · 🌊 변동성"]

ICON_WIDTH = 64            # 가운데 결과 아이콘 크기(px)
COLUMN_RATIO = [5, 1, 5]   # 왼쪽 카드 : 가운데 칸 : 오른쪽 카드

# 화면에 더하는 CSS
# 1) 자리 표시 차트를 흐리게 하고, 마우스 동작(확대·값 표시)을 막는다.
# 2) 소리 플레이어(key가 audio_player_로 시작: 파형 효과음, 결과 알림음, 미리 준비용)는 소리만 내고 화면에는 보이지 않게 한다.
#    'sound_'로 묶지 않는 이유: 시작 화면 효과음 스위치의 key가 sound_toggle이라 스위치까지 숨겨지기 때문이다.
# 3) 종목 카드(key가 card_로 시작)의 최소 높이와 흰 바탕. 숨김·공개 카드의 크기를 비슷하게 맞춘다.
#    테두리 상자는 바탕을 칠하지 않아 페이지 바탕색과 같아 보이므로, 흰색을 칠해 카드처럼 떠 보이게 한다.
#    높이를 고정하면 창 너비에 따라 글자가 줄바꿈될 때 카드 안에 스크롤이 생겨서,
#    '최소' 높이만 정하고 내용이 더 많으면 카드가 늘어나게 했다.
# 4) 모드 고르기 안내창의 버튼(key가 mode_button_로 시작)을 크게 만든다.
# 5) 결과 아이콘 등장 효과: 정답·무승부는 작게 시작해 커지며 튀어나오고(pop), 오답은 좌우로 흔들린다(shake).
#    @keyframes는 애니메이션의 단계별 모양을 정하는 CSS 문법이다. 아이콘이 처음 화면에 나타날 때 한 번 실행된다.
# 6) 시작 화면 배너(show_start_banner): 사진 위 왼쪽 아래에 태그와 큰 흰 제목을 겹쳐 쓴다.
#    사진 자체는 배너 함수가 style 속성으로 넣고, 여기서는 크기·글자 모양만 정한다.
CUSTOM_CSS = """
<style>
.start-banner {
    height: 340px;
    border-radius: 24px;
    background-size: cover;
    background-position: center right;
    display: flex;
    flex-direction: column;
    justify-content: flex-end;   /* 글자를 배너 아래쪽에 모은다 */
    padding: 32px 40px;
    margin-bottom: 8px;
}
.start-banner-tag {
    display: inline-block;
    margin: 0 6px 10px 0;
    padding: 4px 12px;
    border-radius: 999px;
    background: rgba(255, 255, 255, 0.16);
    color: #FFFFFF;
    font-size: 0.9rem;
}
.start-banner-title {
    color: #FFFFFF;
    font-size: 3rem;
    font-weight: 800;
    line-height: 1.2;
    margin: 0;
}
.start-banner-text {
    color: rgba(255, 255, 255, 0.85);
    font-size: 1.05rem;
    margin: 8px 0 0 0;
}
[class*="st-key-placeholder_chart"] {
    filter: blur(4px);
    pointer-events: none;
}
[class*="st-key-audio_player_"] {
    display: none;
}
[class*="st-key-card_"] {
    min-height: 430px;   /* 공개 카드의 실제 높이(약 425px, 창 너비 1100~1366px에서 측정)에 맞춘다 */
    background-color: #FFFFFF;   /* 옅은 회청색 페이지 바탕(config.toml) 위에 흰 카드로 보이게 */
}
.st-key-outcome_icon_correct img, .st-key-outcome_icon_draw img {
    animation: pop 0.45s ease-out;
}
.st-key-outcome_icon_wrong img {
    animation: shake 0.5s ease-in-out;
}
[class*="st-key-mode_button_"] button {
    min-height: 240px;   /* 모드 고르기 버튼을 크게(안내창도 그만큼 길어진다) */
}
[class*="st-key-mode_button_"] button p {
    font-size: 1.1rem;   /* 버튼 안 글자도 조금 크게 */
    line-height: 1.8;
}
@keyframes pop {
    0%   { transform: scale(0.2); opacity: 0; }
    70%  { transform: scale(1.2); opacity: 1; }
    100% { transform: scale(1); }
}
@keyframes shake {
    0%, 100% { transform: translateX(0); }
    20% { transform: translateX(-10px); }
    40% { transform: translateX(10px); }
    60% { transform: translateX(-6px); }
    80% { transform: translateX(6px); }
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


def play_sound(sound_bytes: bytes, key: str) -> None:
    """효과음(WAV 바이트)을 자동 재생한다. 플레이어는 CSS로 숨긴다.

    key: 플레이어 상자 이름. "audio_player_"로 시작해야 CSS가 숨긴다. 한 화면에 소리가 둘(파형, 결과 알림음)이라
        이름이 겹치지 않게 따로 받는다.
    브라우저는 사용자가 누르지 않은 소리를 막지만, 직전에 Higher/Lower 버튼을 눌렀으므로 대개 허용된다.
    """
    with st.container(key=key):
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
    with st.container(key="audio_player_preload"):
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


def format_volatility(volatility: float) -> str:
    """변동성을 퍼센트 문자열로 바꾼다(항상 0 이상이라 부호 없음). 예: 0.0185 → '1.85%'"""
    return f"{volatility * 100:.2f}%"


def format_mode_value(game_mode: str, value: float) -> str:
    """게임 모드에 맞게 비교 값을 글자로 바꾼다(색 없음). 요약 표에 쓴다."""
    if game_mode == MODE_RETURN:
        return format_return(value)
    return format_volatility(value)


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


@st.dialog("게임 방법", width="large")   # 넓게: 모드 설명까지 스크롤 없이 보이도록
def show_rules_dialog() -> None:
    """'게임 방법' 안내창. 공통 규칙과 모드별 계산 기준을 보여준다."""
    st.markdown("**공통 규칙**")
    st.markdown(
        "- 오른쪽 종목의 값이 왼쪽보다 **크면 ▲ Higher**, 작으면 **▼ Lower**를 고르세요. "
        "무엇을 비교할지는 게임 시작 때 고르는 모드가 정합니다.\n"
        "- 1라운드는 두 종목 모두 가려져 있습니다. 맞히면 오른쪽 종목이 왼쪽으로 옮겨지고(값 공개), "
        "오른쪽에 새 종목이 등장합니다. 오른쪽에는 이번 판에 아직 나오지 않은 종목이 먼저 나오고, 모두 나온 뒤에는 이미 나온 종목도 다시 나옵니다.\n"
        "- 틀리면 게임이 끝납니다. 값이 같으면 무승부로 연승이 유지됩니다.\n"
        "- 가격은 최근 1개월 조정 가격을 씁니다."
    )
    st.markdown(f"**{MODE_TEXTS[MODE_RETURN]['title']}**")
    st.markdown(
        "- **최근 1개월 동안 얼마나 크게 움직였는지**(절대 수익률)를 비교합니다.\n"
        "- 오르든 내리든 크기만 봅니다. +22%보다 -37%가 더 크게 움직인 것입니다.\n"
        "- 수익률은 `마지막 가격 / 첫 가격 - 1`로 계산합니다."
    )
    st.markdown(f"**{MODE_TEXTS[MODE_VOLATILITY]['title']}**")
    st.markdown(
        "- **하루하루 얼마나 크게 출렁였는지**(일별 변동성)를 비교합니다.\n"
        "- 일별 변동성은 최근 1개월 동안의 **하루 수익률(전날 대비 변화율)들의 표준편차**입니다. "
        "클수록 날마다 크게 오르내린 종목입니다.\n"
        "- 한 달 내내 크게 오르내렸지만 제자리로 돌아온 종목은 수익률은 작아도 변동성은 큽니다. "
        "반대로 매일 조금씩 꾸준히 오른 종목은 수익률은 커도 변동성은 작습니다."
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


@st.dialog("모드를 고르세요", width="large")
def show_mode_dialog(start_game: Callable[[str], None], best_streaks: dict) -> None:
    """'게임 시작' 안내창. 모드마다 큰 버튼을 두고, 누르면 그 모드로 바로 게임을 시작한다.

    start_game: 고른 모드를 받아 새 판 준비를 표시하는 함수(app.py가 넘겨준다). 데이터는 안내창이 닫힌 뒤 불러온다.
        게임 상태를 바꾸는 일은 app.py가 맡으므로, 이 화면은 버튼이 눌렸을 때 그 함수를 부르기만 한다.
    best_streaks: 모드별 이번 접속 최고 연승. 기록이 있으면 버튼에 한 줄 더 쓴다.
    """
    columns = st.columns(len(GAME_MODES))
    for column, game_mode in zip(columns, GAME_MODES):
        texts = MODE_TEXTS[game_mode]
        with column:
            label = f"**{texts['title']}**  \n{texts['summary']}"
            if best_streaks[game_mode] > 0:
                label += f"  \n🏆 내 최고 기록 {best_streaks[game_mode]}"
            if st.button(label, key=f"mode_button_{game_mode}", width="stretch"):
                start_game(game_mode)
                st.rerun()   # 안내창을 닫고 게임 화면을 처음부터 다시 그린다


@st.cache_data
def load_image_as_data_url(image_path: Path) -> str:
    """사진 파일을 HTML에 바로 넣을 수 있는 data URL 문자열로 바꾼다.

    st.image는 사진 위에 글자를 겹쳐 쓸 수 없어서, 사진을 CSS 배경으로 쓰려고 글자(base64)로 바꾼다.
    base64는 그림 같은 바이트를 영문·숫자 글자로 옮겨 적는 방식이다. 같은 파일을 매번 읽지 않게 캐시한다.
    """
    encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"


def show_start_banner() -> None:
    """시작 화면 맨 위 배너: 사진 위에 태그, 큰 제목, 한 줄 설명을 겹쳐 그린다(모양은 CUSTOM_CSS 6번)."""
    image_url = load_image_as_data_url(BANNER_IMAGE)
    tags_html = "".join(f'<span class="start-banner-tag">{tag}</span>' for tag in BANNER_TAGS)
    banner_html = (
        f'<div class="start-banner" style="background-image: url({image_url});">'
        f"<div>{tags_html}</div>"
        '<div class="start-banner-title">더 크게 움직인 주식은?</div>'
        '<p class="start-banner-text">두 종목 중 최근 1개월 동안 더 크게 움직인 쪽을 맞혀보세요.</p>'
        "</div>"
    )
    st.markdown(banner_html, unsafe_allow_html=True)


def show_start_screen(stocks: list[dict], start_game: Callable[[str], None], best_streaks: dict) -> None:
    """시작 화면을 그린다. '게임 시작'을 누르면 모드 고르기 안내창을 연다.

    stocks: '종목 목록' 안내창에 보여줄 후보 종목 목록
    start_game, best_streaks: 모드 고르기 안내창에 넘긴다(show_mode_dialog 참고)
    """
    show_start_banner()

    start_column, rules_column, list_column = st.columns(3)
    with start_column:
        if st.button("게임 시작", type="primary", width="stretch"):
            show_mode_dialog(start_game, best_streaks)
    with rules_column:
        if st.button("게임 방법", width="stretch"):
            show_rules_dialog()
    with list_column:
        if st.button("종목 목록", width="stretch"):
            show_stock_list_dialog(stocks)


def show_header(game_mode: str) -> tuple[DeltaGenerator, bool]:
    """윗줄에 연승 자리, 게임 모드에 맞는 질문, '처음으로' 버튼을 그린다.

    연승 숫자는 이 함수가 그리지 않고 자리(st.empty)만 만든다. 듣기 단계에서는 이번 라운드 결과를
    반영하기 전 연승을 보여주다가, 공개할 때 새 연승으로 바꿔야 하기 때문이다(show_streak).
    반환값: (연승 자리, '처음으로'를 눌렀으면 True)
    """
    # 연승 칸은 '🔥 연승 12 최고 15'처럼 두 자리 숫자도 한 줄에 들어가게 넉넉히 둔다.
    streak_column, question_column, home_column = st.columns([1.5, 3.5, 1], vertical_alignment="center")
    with streak_column:
        streak_slot = st.empty()
    with question_column:
        st.markdown(MODE_TEXTS[game_mode]["question"])
    with home_column:
        with st.container(horizontal_alignment="right"):
            home_clicked = st.button("🏠 처음으로", key="go_home", width="content")
    return streak_slot, home_clicked


def show_streak(streak_slot: DeltaGenerator, streak: int, best_streak: int) -> None:
    """윗줄의 연승 자리에 연승을 큰 글씨로, 그 옆에 이번 접속 최고 기록을 작게 쓴다.

    같은 자리에 다시 부르면 숫자가 바뀐다.
    """
    #  : 줄바꿈되지 않는 공백. 칸이 좁아도 '최고'와 숫자가 서로 다른 줄로 갈라지지 않게 한다.
    streak_slot.markdown(f"### 🔥 연승 {streak} :small[:gray[최고 {best_streak}]]")


def show_best_record(final_streak: int, best_at_game_start: int, best_streak: int) -> None:
    """게임 오버 때 이번 판이 새 최고 기록인지 알려준다(이번 접속 동안, 지금 모드 기준).

    final_streak: 이번 판의 최종 연승 / best_at_game_start: 이번 판을 시작할 때의 최고 기록
    best_streak: 지금의 최고 기록
    """
    if final_streak > best_at_game_start:
        st.success(f"🎉 새 최고 기록! 연승 {final_streak}")
    else:
        st.caption(f"🏆 이번 접속 최고 기록: 연승 {best_streak}")


def show_card_title(stock: dict) -> None:
    """카드 1줄: 기업 이름 + ticker·시장"""
    with st.container(horizontal=True, vertical_alignment="bottom"):
        st.markdown(f"#### {stock['name']}", width="content")
        st.caption(f"{stock['ticker']} · {stock['market']} 시장", width="content")


def show_hidden_return() -> None:
    """숨김 카드 2줄: 비교 값(수익률·변동성) 자리에 물음표"""
    with st.container(horizontal=True, vertical_alignment="bottom"):
        st.markdown("### ❓", width="content")
        st.caption("비공개", width="content")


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
    stock: dict, side: str, stage: str, game_mode: str, revealed: dict | None,
    y_range: tuple[float, float] | None = None, with_buttons: bool = False,
) -> str | None:
    """종목 카드 하나를 테두리 상자로 그린다(최소 높이는 CSS가 정한다).

    side: "left" 또는 "right". 같은 화면의 두 카드를 구분하는 이름에 쓴다.
    stage: "question", "listening", "result" 중 하나. 카드 key(card_단계_방향)에 넣는다.
        결과 화면은 한 번 실행되는 동안 듣기 카드와 결과 카드를 차례로 그리는데, key가 같으면 오류가 나기 때문이다.
    game_mode: 게임 모드. 큰 숫자와 차트 종류(수익률: 선, 변동성: 막대)를 정한다.
    revealed: 공개할 때 {"value", "prices", "period_return", "last_trade_time", "is_intraday"}, 숨길 때 None
        value는 게임 모드에 맞는 비교 값(수익률 모드면 period_return과 같고, 변동성 모드면 일별 변동성)
    y_range: 차트 세로축 범위(%). None이면 이 종목 범위로 정한다.
    with_buttons: 숨긴 카드 안에 Higher/Lower 버튼을 넣을지 여부
    반환값: 버튼으로 고른 값(HIGHER 또는 LOWER), 고르지 않았으면 None
    """
    choice = None
    with st.container(border=True, key=f"card_{stage}_{side}"):
        show_card_title(stock)

        if revealed is None:
            # 숨김 상태: 비교 값(수익률·변동성) 자리에 물음표, (오른쪽이면) 선택 버튼, 흐린 자리 표시 차트
            show_hidden_return()
            if with_buttons:
                choice = show_choice_buttons()
            chart.show_placeholder_chart(f"placeholder_chart_{side}", game_mode)
        else:
            prices = revealed["prices"]
            period_return = revealed["period_return"]
            market = stock["market"]

            colored_return = colorize(format_return(period_return), period_return)

            # 2줄: 비교 값. 수익률 모드는 수익률(오르내림 색), 변동성 모드는 변동성(방향이 없어 색 없음)
            if game_mode == MODE_RETURN:
                st.markdown(f"### {colored_return}")
            else:
                with st.container(horizontal=True, vertical_alignment="bottom"):
                    st.markdown(f"### {format_volatility(revealed['value'])}", width="content")
                    st.caption("일별 변동성", width="content")

            # 3~5줄: 작은 글씨로 쓰되, 이름표(시작·최고·기간 등)만 회색으로 두고 값은 진한 굵은 글씨로 써서
            # 무엇이 중요한지 한눈에 보이게 한다. 가격은 차트와 같은 일별 가격 기준이다.
            first_price = format_price(prices.iloc[0], market)
            last_price = format_price(prices.iloc[-1], market)
            highest_price = format_price(prices.max(), market)
            lowest_price = format_price(prices.min(), market)
            price_change_line = f":gray[시작] **{first_price}** → :gray[마지막] **{last_price}**"
            if game_mode != MODE_RETURN:
                # 변동성 모드에서는 수익률을 참고로 가격 줄 끝에 붙인다.
                price_change_line += f" ({colored_return})"
            price_range_line = f":gray[최고] **{highest_price}** · :gray[최저] **{lowest_price}**"

            # 기간: 시장마다 거래일이 달라 종목별로 표시한다.
            period_text = (
                f"📅 :gray[기간] **{prices.index[0].strftime('%m-%d')} ~ {prices.index[-1].strftime('%m-%d')}**"
                f" :gray[({len(prices)}거래일)]"
            )
            show_small_lines([price_change_line, price_range_line, period_text])

            chart.show_mode_chart(game_mode, prices, y_range)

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
    if outcome == OUTCOME_WRONG:
        caption = f"정답: {CHOICE_LABELS[correct_choice]}"
    else:
        caption = OUTCOME_LABELS[outcome]

    # 이 상자 안의 아이콘·문구·버튼을 가로 가운데에 놓는다.
    with st.container(horizontal_alignment="center"):
        with st.container(key=f"outcome_icon_{outcome}", horizontal_alignment="center"):   # CSS 등장 효과용 이름
            st.image(OUTCOME_ICONS[outcome], width=ICON_WIDTH)
        st.caption(caption, width="content")
        if outcome == OUTCOME_WRONG:
            return st.button("다시 하기", key="restart", type="primary", width="stretch")
        # 정답·무승부: 다음 종목 조회가 늦어져도 멈춘 화면으로 보이지 않게 안내한다.
        st.caption("곧 다음 라운드", width="content")   # 가운데 칸이 좁아 짧은 문구를 쓴다
    return False


def show_middle_listening() -> None:
    """듣기 단계에 가운데 칸에 '듣는 중'을 보여준다."""
    with st.container(horizontal_alignment="center"):
        st.subheader("🔊", anchor=False, width="content")
        st.caption("듣는 중…", width="content")


def show_question(game_mode: str, left_stock: dict, left_result: dict | None, right_stock: dict) -> str | None:
    """문제 화면을 그린다. Higher/Lower 버튼은 오른쪽 카드 안에 있다.

    game_mode: 게임 모드(show_card 참고)
    left_result: 왼쪽 카드를 공개할 때 show_card의 revealed와 같은 dict, 1라운드처럼 숨길 때 None
    반환값: 고른 값(HIGHER 또는 LOWER), 아직 고르지 않았으면 None
    """
    # 카드 줄을 상자 하나로 감싼다. 결과 화면(app.py의 render_result)도 st.empty() 상자 안에 카드 줄을 그리므로,
    # 깊이를 같게 해야 다음 화면이 이 화면의 요소를 같은 자리에서 덮어쓴다. 깊이가 다르면 듣는 동안
    # 이 화면의 VS·오른쪽 카드가 아래에 남아 보인다(Streamlit은 이전 화면 요소를 실행이 끝날 때 지운다).
    with st.container():
        left_column, middle_column, right_column = st.columns(COLUMN_RATIO, vertical_alignment="center")
        with left_column:
            show_card(left_stock, "left", "question", game_mode, left_result)
        with middle_column:
            show_middle_vs()
        with right_column:
            choice = show_card(right_stock, "right", "question", game_mode, None, with_buttons=True)
    return choice


def show_listening(
    game_mode: str, left_stock: dict, left_result: dict | None, right_stock: dict, chosen: str,
) -> DeltaGenerator:
    """듣기 화면을 그린다. 문제 화면과 같은 배치에서 가운데에 '듣는 중'이 뜬다.

    오른쪽 카드는 수익률을 아직 숨기고, 고른 버튼을 강조한 채(누를 수 없음) 차트 자리만 비워 둔다.
    그 자리에 chart.draw_chart_gradually가 차트를 조금씩 그린다. 버튼까지 문제 화면과 같은 순서로 두는 이유는,
    문제 화면 요소가 같은 자리에서 덮어써져야 듣는 동안 흐린 차트 등이 남아 보이지 않기 때문이다.
    효과음이 끝나면 app.py가 이 화면 전체를 결과 화면으로 바꿔 그린다.
    game_mode, left_result: show_question과 같다(1라운드면 left_result는 None)
    chosen: 플레이어가 고른 값(HIGHER 또는 LOWER)
    반환값: 오른쪽 카드의 차트 자리(st.empty)
    """
    left_column, middle_column, right_column = st.columns(COLUMN_RATIO, vertical_alignment="center")
    with left_column:
        show_card(left_stock, "left", "listening", game_mode, left_result)
    with middle_column:
        show_middle_listening()
    with right_column:
        with st.container(border=True, key="card_listening_right"):
            show_card_title(right_stock)
            show_hidden_return()
            show_choice_buttons(chosen=chosen)
            chart_slot = st.empty()
    return chart_slot


def show_result(
    game_mode: str, left_stock: dict, left_result: dict, right_stock: dict, right_result: dict,
    outcome: str, correct_choice: str | None,
) -> bool:
    """결과 화면을 그린다. 문제 화면과 같은 배치에서 카드만 공개 상태로 바뀌고, 가운데에 결과 아이콘이 뜬다.

    두 차트의 세로축 범위를 같게 맞춰, 차트 모양만 보고도 크기를 비교할 수 있게 한다.
    반환값: 오답일 때 가운데의 '다시 하기' 버튼을 눌렀으면 True
    """
    shared_y_range = chart.get_result_y_range(game_mode, left_result, right_result)

    left_column, middle_column, right_column = st.columns(COLUMN_RATIO, vertical_alignment="center")
    with left_column:
        show_card(left_stock, "left", "result", game_mode, left_result, y_range=shared_y_range)
    with middle_column:
        restart_clicked = show_middle_outcome(outcome, correct_choice)
    with right_column:
        show_card(right_stock, "right", "result", game_mode, right_result, y_range=shared_y_range)
    return restart_clicked


def show_round_summary(round_history: list[dict], game_mode: str) -> None:
    """게임 오버 때 이번 판의 대진 요약 표를 보여준다. 비교 값 열 이름과 형식은 게임 모드를 따른다."""
    st.markdown("**이번 판 대진 요약**")

    value_name = MODE_TEXTS[game_mode]["value_name"]
    rows = []
    for record in round_history:
        rows.append({
            "라운드": record["round"],
            "왼쪽": record["left_name"],
            f"왼쪽 {value_name}": format_mode_value(game_mode, record["left_value"]),
            "오른쪽": record["right_name"],
            f"오른쪽 {value_name}": format_mode_value(game_mode, record["right_value"]),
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
        "비공식 오픈소스 라이브러리)로 받은 조정 가격입니다. 장중 가격은 실시간이 아닙니다. "
        "Yahoo 시세 자체가 거래소에 따라 늦을 수 있고(예: 한국거래소 20분), 이 앱은 가격을 최대 10분 캐시하며 "
        "한 판 동안 고정합니다. 부정확할 수 있습니다."
    )
    st.caption(
        "아이콘: Ampeross(Qetto 2 Icons), Hopstarter(Button Icons, CC BY-NC-ND 4.0), "
        "Bootstrap Team(Bootstrap Icons, MIT) · Icon Archive 제공. 자세한 출처는 프로젝트 폴더의 CREDITS.md 참고."
    )
