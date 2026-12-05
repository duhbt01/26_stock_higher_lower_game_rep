"""앱 진입점: 세션 상태를 관리하고, 데이터·규칙·화면 모듈을 연결한다.

실행: streamlit run app.py
"""

import random
import time

import streamlit as st
from streamlit.delta_generator import DeltaGenerator   # st.empty() 같은 '화면 자리'의 자료형

import chart
import ui
from game_logic import (
    GAME_MODES, MODE_RETURN, OUTCOME_CORRECT, OUTCOME_DRAW, OUTCOME_WRONG,
    calculate_mode_value, calculate_period_return, judge_higher_lower, make_pair, pick_next_challenger,
)
from sound import SOUND_SECONDS, make_mode_sound, make_outcome_sound, make_silence
from stock_data import STATUS_INVALID, STATUS_NETWORK_ERROR, STATUS_OK, load_stock_prices
from stock_universe import STOCKS, get_all_tickers, get_stock_by_ticker

# 비정상 데이터 종목을 제외하며 대진을 다시 뽑는 최대 횟수 (무한 재시도 방지)
# 네트워크 오류는 다시 뽑지 않고 바로 안내한다(다시 뽑으면 이미 받아둔 종목이 유리해지기 때문).
MAX_PAIR_ATTEMPTS = 5
# 정답·무승부일 때 결과를 보여준 뒤 다음 라운드로 넘어가기까지 기다리는 시간(초)
AUTO_ADVANCE_SECONDS = 3.0   # 사용성 테스트에서 2초는 너무 짧다는 의견이 있어 늘렸다
# 결과 공개 전 효과음을 듣는 시간(초). 브라우저가 소리를 받아 재생을 시작하기까지 잠깐 걸려 조금 더 기다린다.
LISTEN_SECONDS = SOUND_SECONDS + 0.2

DATA_ERROR_MESSAGE = (
    "주가 데이터를 불러오지 못했습니다. 인터넷 연결을 확인한 뒤 다시 시도해 주세요. "
    "지금까지의 연승은 그대로 유지됩니다."
)


def reset_game_state() -> None:
    """새 판을 위해 게임 상태를 처음 값으로 되돌린다."""
    st.session_state.streak = 0
    st.session_state.used_pairs = set()          # 이번 순환에서 이미 나온 대진
    st.session_state.seen_tickers = set()        # 이번 판에서 이미 화면에 나온 종목
    st.session_state.excluded_tickers = set()    # 이번 판에서 비정상 데이터로 제외된 종목
    st.session_state.price_snapshot = {}         # 이번 판에서 받은 가격 정보 (ticker → load_stock_prices가 준 dict)
    st.session_state.left_ticker = None          # 왼쪽 카드 종목 (1라운드 전에는 None)
    st.session_state.right_ticker = None         # 오른쪽 카드 종목
    st.session_state.round_history = []          # 라운드별 결과 기록
    st.session_state.data_error = None           # 데이터 문제 안내 문구
    # 이번 판을 시작할 때의 최고 기록. 게임 오버 때 이 값을 넘었으면 '새 최고 기록'이다.
    st.session_state.best_at_game_start = get_best_streak()


def get_best_streak() -> int:
    """지금 게임 모드의 이번 접속 최고 연승을 돌려준다."""
    return st.session_state.best_streaks[st.session_state.game_mode]


def init_session_state() -> None:
    """앱을 처음 열었을 때만 세션 상태를 만든다. 아래 값들은 새 판을 시작해도 유지한다."""
    if "sound_enabled" not in st.session_state:
        st.session_state.sound_enabled = True    # 효과음 설정
    if "game_mode" not in st.session_state:
        st.session_state.game_mode = MODE_RETURN  # 게임 모드(수익률/변동성). 시작 화면에서만 바꾼다.
    if "best_streaks" not in st.session_state:
        # 모드별 이번 접속 최고 연승. 새로고침하면 사라진다(서버 저장소 없이 세션에만 보관).
        st.session_state.best_streaks = {game_mode: 0 for game_mode in GAME_MODES}
    if "start_requested" not in st.session_state:
        st.session_state.start_requested = False  # 모드 버튼을 눌러 새 판 준비를 기다리는 중인지
    if "phase" not in st.session_state:
        st.session_state.phase = "start"         # "start" → "question" → "result"
        reset_game_state()                       # 위의 모드·최고 기록이 먼저 있어야 한다


def start_game(game_mode: str) -> None:
    """고른 모드로 새 판을 준비하라고 표시한다. 시작 화면의 모드 고르기 안내창에서 버튼을 누르면 불린다.

    데이터는 여기서 바로 불러오지 않는다. 안내창 안에서 불러오면 로딩 문구가 좁은 안내창 아래에 잘려 보이기 때문이다.
    대신 표시(start_requested)만 남기고, 안내창이 닫힌 뒤 main()이 본 화면에서 불러온다.
    """
    st.session_state.game_mode = game_mode
    reset_game_state()
    st.session_state.start_requested = True


def go_home() -> None:
    """이번 판을 끝내고(연승 사라짐) 시작 화면으로 돌아간다."""
    reset_game_state()
    st.session_state.phase = "start"


def load_into_snapshot(ticker: str) -> str:
    """종목 가격을 이번 판의 스냅샷에 넣고, 조회 상태(STATUS_OK/INVALID/NETWORK_ERROR)를 돌려준다.

    이미 받은 종목이면 다시 조회하지 않는다(한 판 동안 가격 고정).
    비정상 데이터면 그 종목을 이번 판에서 제외한다. 네트워크 오류면 제외하지 않는다.
    """
    snapshot = st.session_state.price_snapshot
    if ticker in snapshot:
        return STATUS_OK

    status, stock_prices = load_stock_prices(ticker)
    if status == STATUS_OK:
        snapshot[ticker] = stock_prices          # 종가와 시세 시각 정보를 함께 고정한다
    elif status == STATUS_INVALID:
        st.session_state.excluded_tickers.add(ticker)
    return status


def get_candidate_tickers() -> list[str]:
    """이번 판에서 아직 제외되지 않은 후보 ticker 목록을 돌려준다."""
    candidates = []
    for ticker in get_all_tickers():
        if ticker not in st.session_state.excluded_tickers:
            candidates.append(ticker)
    return candidates


def prepare_next_round() -> bool:
    """다음 라운드의 왼쪽·오른쪽 종목을 준비한다. 성공하면 True를 돌려준다.

    1라운드(left_ticker가 None)에는 왼쪽 종목도 새로 고르고,
    그 뒤로는 left_ticker를 그대로 두고 새 오른쪽 종목만 고른다.
    비정상 데이터 종목은 제외하고 MAX_PAIR_ATTEMPTS번까지 다시 뽑는다.
    네트워크 오류는 다시 뽑지 않고 바로 멈춘다. 다시 뽑으면 조회가 필요 없는 '이미 받아둔 종목'만
    통과하게 되어, 오프라인에서 수익률을 아는 종목만 나오는 꼼수가 생기기 때문이다(시행착오.md 11번).
    준비하지 못하면 data_error에 안내 문구를 남기고 False를 돌려준다.
    """
    for _attempt in range(MAX_PAIR_ATTEMPTS):
        candidates = get_candidate_tickers()

        left_ticker = st.session_state.left_ticker
        if left_ticker is None:                  # 1라운드: 왼쪽 종목도 무작위로 고른다
            if len(candidates) == 0:
                break
            left_ticker = random.choice(candidates)
            left_status = load_into_snapshot(left_ticker)
            if left_status == STATUS_NETWORK_ERROR:
                break
            if left_status == STATUS_INVALID:
                continue

        picked = pick_next_challenger(
            left_ticker, candidates, st.session_state.used_pairs, st.session_state.seen_tickers
        )
        if picked is None:                       # 왼쪽 말고는 후보가 없어 대진을 만들 수 없음
            break
        right_ticker, is_new_cycle = picked
        if is_new_cycle:                         # 왼쪽 종목과 붙일 상대를 다 썼으니 기록을 비우고 새 순환
            st.session_state.used_pairs = set()

        right_status = load_into_snapshot(right_ticker)
        if right_status == STATUS_NETWORK_ERROR:
            break
        if right_status == STATUS_INVALID:
            continue

        # 두 종목 데이터를 모두 받은 뒤에만 '이미 나온 대진'과 '이미 나온 종목'으로 기록한다.
        st.session_state.used_pairs.add(make_pair(left_ticker, right_ticker))
        st.session_state.seen_tickers.update([left_ticker, right_ticker])
        st.session_state.left_ticker = left_ticker
        st.session_state.right_ticker = right_ticker
        st.session_state.data_error = None
        st.session_state.phase = "question"
        return True

    st.session_state.data_error = DATA_ERROR_MESSAGE
    return False


def start_next_round() -> None:
    """로딩 안내를 보여주며 다음 라운드를 준비한다."""
    with st.spinner("주가 데이터를 불러오는 중..."):
        prepare_next_round()


def get_period_return(ticker: str) -> float:
    """스냅샷에 저장된 종가로 종목의 기간 수익률을 계산한다."""
    return calculate_period_return(st.session_state.price_snapshot[ticker]["prices"])


def get_mode_value(ticker: str) -> float:
    """스냅샷에 저장된 종가로, 지금 게임 모드에서 비교할 값(수익률 또는 변동성)을 계산한다."""
    return calculate_mode_value(st.session_state.game_mode, st.session_state.price_snapshot[ticker]["prices"])


def build_revealed_card(ticker: str) -> dict:
    """공개 카드에 보여줄 정보(게임 모드에 맞는 비교 값, 종가, 수익률, 마지막 체결 시각, 장중 여부)를 모은다."""
    stock_prices = st.session_state.price_snapshot[ticker]
    return {
        "value": get_mode_value(ticker),
        "prices": stock_prices["prices"],
        "period_return": get_period_return(ticker),
        "last_trade_time": stock_prices["last_trade_time"],
        "is_intraday": stock_prices["is_intraday"],
    }


def handle_choice(choice: str) -> None:
    """플레이어의 Higher/Lower 선택을 판정하고, 연승과 라운드 기록을 갱신한다."""
    left_ticker = st.session_state.left_ticker
    right_ticker = st.session_state.right_ticker
    left_value = get_mode_value(left_ticker)       # 게임 모드에 따라 수익률 또는 변동성
    right_value = get_mode_value(right_ticker)

    best_before_round = get_best_streak()       # 듣는 동안에는 이 값을 보여준다(정답이 미리 드러나지 않게)
    correct_choice = judge_higher_lower(left_value, right_value)
    if correct_choice is None:
        outcome = OUTCOME_DRAW                   # 무승부: 연승 유지
    elif choice == correct_choice:
        outcome = OUTCOME_CORRECT
        st.session_state.streak += 1
        # 최고 기록은 연승이 오를 때마다 갱신한다. '처음으로'로 중간에 나가도 기록이 남는다.
        if st.session_state.streak > best_before_round:
            st.session_state.best_streaks[st.session_state.game_mode] = st.session_state.streak
    else:
        outcome = OUTCOME_WRONG                  # 오답: 이번 판 종료

    st.session_state.round_history.append({
        "round": len(st.session_state.round_history) + 1,
        "left_ticker": left_ticker,
        "left_name": get_stock_by_ticker(left_ticker)["name"],
        "left_value": left_value,
        "right_ticker": right_ticker,
        "right_name": get_stock_by_ticker(right_ticker)["name"],
        "right_value": right_value,
        "choice": choice,
        "correct_choice": correct_choice,
        "outcome": outcome,
        "best_before_round": best_before_round,
    })
    st.session_state.phase = "result"


def advance_after_delay(previous_right_ticker: str) -> None:
    """잠깐 기다린 뒤 다음 라운드로 넘어간다. 직전 오른쪽 종목이 새 왼쪽 종목이 된다.

    기다리는 동안 다음 오른쪽 종목 데이터를 미리 받아, 넘어갈 때 지연이 없게 한다.
    """
    started_at = time.time()
    st.session_state.left_ticker = previous_right_ticker
    st.session_state.right_ticker = None
    prepare_next_round()

    elapsed_seconds = time.time() - started_at
    if elapsed_seconds < AUTO_ADVANCE_SECONDS:
        time.sleep(AUTO_ADVANCE_SECONDS - elapsed_seconds)
    st.rerun()


def render_question() -> None:
    """문제 화면을 보여주고, 선택하면 판정한다. 1라운드에는 왼쪽 카드도 숨긴다."""
    left_ticker = st.session_state.left_ticker
    right_ticker = st.session_state.right_ticker

    is_first_round = len(st.session_state.round_history) == 0
    left_result = None
    if not is_first_round:
        left_result = build_revealed_card(left_ticker)

    choice = ui.show_question(
        st.session_state.game_mode, get_stock_by_ticker(left_ticker), left_result, get_stock_by_ticker(right_ticker)
    )
    if st.session_state.sound_enabled:
        # 듣기 단계에서 소리·차트가 늦게 시작하지 않도록 오디오 플레이어를 미리 준비해 둔다.
        ui.preload_audio_player(make_silence())
    if choice is not None:
        handle_choice(choice)
        st.rerun()


def render_result(streak_slot: DeltaGenerator) -> None:
    """방금 라운드의 결과와 두 종목의 수익률·차트를 공개한다.

    효과음이 켜져 있으면 먼저 오른쪽 카드를 숨긴 채 그 종목의 가격 흐름을 소리로 들려주고(듣기),
    소리가 끝난 뒤 같은 자리를 결과 화면으로 바꿔 그린다. 꺼져 있으면 바로 공개한다.
    정답·무승부면 잠시 뒤 자동으로 다음 라운드로, 오답이면 대진 요약과 '다시 시작'을 보여준다.
    streak_slot: 윗줄의 연승 자리. 듣는 동안에는 이번 라운드 전 연승을, 공개할 때 새 연승을 쓴다.
    """
    record = st.session_state.round_history[-1]
    game_mode = st.session_state.game_mode
    left_stock = get_stock_by_ticker(record["left_ticker"])
    right_stock = get_stock_by_ticker(record["right_ticker"])
    left_result = build_revealed_card(record["left_ticker"])
    right_result = build_revealed_card(record["right_ticker"])

    # st.empty(): 한 자리를 먼저 '듣기' 화면으로 채웠다가, 나중에 '결과' 화면으로 갈아 끼운다.
    body = st.empty()
    # 듣기와 결과 알림음은 라운드마다 한 번만 한다. 오답 화면에서 '다시 하기'를 누르면 이 함수가 처음부터
    # 다시 실행되는데, 그때 듣기를 또 하면 버튼 반응이 1초 넘게 늦어지고 알림음도 다시 울리기 때문이다.
    first_reveal_with_sound = st.session_state.sound_enabled and not record.get("listened", False)
    if first_reveal_with_sound:
        # 연승은 선택 순간 이미 올라 있지만(handle_choice), 듣는 동안에는 오르기 전 값을 보여 긴장감을 지킨다.
        streak_before_round = st.session_state.streak
        if record["outcome"] == OUTCOME_CORRECT:
            streak_before_round -= 1
        ui.show_streak(streak_slot, streak_before_round, record["best_before_round"])

        # 듣기 화면은 문제 화면과 같게 그린다. 1라운드는 왼쪽 카드도 아직 숨긴다.
        listening_left_result = None if record["round"] == 1 else left_result
        with body.container():
            chart_slot = ui.show_listening(game_mode, left_stock, listening_left_result, right_stock, record["choice"])
        # 플레이어는 body 바깥에 둔다. body를 갈아 끼워도 소리가 끊기지 않게 하기 위해서다.
        ui.play_sound(make_mode_sound(game_mode, right_result["prices"]), key="audio_player_wave")
        # 소리가 나는 동안 오른쪽 차트를 하루씩 그린다. 축은 결과 화면과 같게 해 공개 때 튀지 않게 한다.
        y_range = chart.get_result_y_range(game_mode, left_result, right_result)
        chart.draw_chart_gradually(chart_slot, game_mode, right_result["prices"], y_range, SOUND_SECONDS)
        time.sleep(LISTEN_SECONDS - SOUND_SECONDS)   # 소리 재생이 조금 늦게 시작된 만큼 끝까지 기다린다
        record["listened"] = True

    ui.show_streak(streak_slot, st.session_state.streak, get_best_streak())
    with body.container():
        restart_clicked = ui.show_result(
            game_mode, left_stock, left_result, right_stock, right_result,
            record["outcome"], record["correct_choice"],
        )
    if first_reveal_with_sound:
        ui.play_sound(make_outcome_sound(record["outcome"]), key="audio_player_outcome")

    if record["outcome"] == OUTCOME_WRONG:
        ui.show_best_record(st.session_state.streak, st.session_state.best_at_game_start, get_best_streak())
        ui.show_round_summary(st.session_state.round_history, st.session_state.game_mode)
        if restart_clicked:
            reset_game_state()
            start_next_round()
            st.rerun()
    else:
        advance_after_delay(record["right_ticker"])


def main() -> None:
    st.set_page_config(page_title="더 크게 움직인 주식은?", page_icon="📈", layout="wide")
    ui.apply_custom_css()
    init_session_state()

    if st.session_state.data_error is not None:
        if ui.show_data_error(st.session_state.data_error):
            start_next_round()
            st.rerun()
    elif st.session_state.phase == "start":
        # '게임 시작' → 모드 고르기 안내창 → 모드 버튼을 누르면 start_game이 불리고 게임 화면으로 바뀐다.
        ui.show_start_screen(STOCKS, start_game, st.session_state.best_streaks)
        st.session_state.sound_enabled = ui.show_sound_toggle(st.session_state.sound_enabled)
        if st.session_state.start_requested:
            # 모드 고르기 안내창이 닫힌 직후: 시작 화면을 다 그린 뒤 그 아래에 로딩 문구를 보여주며 첫 대진을 준비한다.
            # 화면보다 먼저 준비하면 로딩 문구가 맨 위에 그려져, 아직 지워지지 않은 이전 화면과 겹쳐 보인다.
            st.session_state.start_requested = False
            start_next_round()
            st.rerun()
    else:
        # 문제·결과 화면 공통 윗줄: 연승 자리, 질문, '처음으로' 버튼
        streak_slot, home_clicked = ui.show_header(st.session_state.game_mode)
        if home_clicked:
            go_home()
            st.rerun()
        if st.session_state.phase == "question":
            ui.show_streak(streak_slot, st.session_state.streak, get_best_streak())
            render_question()
        elif st.session_state.phase == "result":
            render_result(streak_slot)

    ui.show_footer()


main()
