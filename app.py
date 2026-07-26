"""
Habit Tracker — v1.4 Apple「ヘルスケア」風 概要UI（Supabase版）

v1.1からの修正:
1. アイコンの文字化け対策（_arrow_right が出る問題）
   → Streamlitのアイコンフォントが読めない環境でも崩れないよう、
     expanderの標準アイコンを隠し、CSSで自前のシェブロン「›」を描画
2. 画面下の固定ナビをやめ、上部のコンパクトなセグメントバーに変更
3. 設定ページを「習慣ごとに開いて編集」する形式に刷新（選択の手間をなくす）
4. ピン留めの図を刷新（アクティビティリング / グラデーションのエリアチャート）

起動方法:
    streamlit run app.py
"""

import datetime

import altair as alt
import pandas as pd
import streamlit as st

import auth    # 認証ロジック（auth.py）
import db      # データ層（db.py / PostgreSQL）
import report  # レポート生成ロジック（report.py）

# ============================================================
# 1. ページ設定
# ============================================================
st.set_page_config(
    page_title="Habit Tracker",
    layout="centered",
    initial_sidebar_state="collapsed",
)

ACCENT = "#5E81AC"

# ヘルスケア風ネオンアクセント（項目ごとに1色ずつ）
NEON = {
    "orange": "#FF9F0A",   # 今日の達成
    "cyan":   "#64D2FF",   # ストリーク
    "pink":   "#FF375F",   # トレンド
    "green":  "#30D158",   # ハイライト
}

CATEGORY_COLORS = {
    "プログラミング": "#5E81AC",
    "クリエイティブ": "#81A1C1",
    "アルバイト": "#A8BBD0",
    "健康": "#6C7A89",
    "その他": "#4C566A",
}

# ============================================================
# 2. カスタムCSS
# ============================================================
st.markdown(
    """
    <style>
      /* ==== iOSフォントスタック（コード表示だけ等幅を維持） ==== */
      html, body, .stApp, .stApp * {
        font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text",
                     "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      }
      .stApp code, .stApp pre, .stApp kbd {
        font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace !important;
      }

      /* ==== 余白 ==== */
      .block-container {
        max-width: 640px;
        padding-top: 0.5rem;
        padding-bottom: 3rem;
        padding-left: 1.1rem;
        padding-right: 1.1rem;
      }
      div[data-testid="stToolbar"] { display: none; }
      #MainMenu { visibility: hidden; }
      footer { display: none; }
      /* ヘッダーを消すとサイドバー（ログアウト）を開くボタンも消えるため透明化に留める */
      /* 透明なヘッダー帯がボタンのクリックを奪わないようにする。
         サイドバーを開くボタンだけクリックを有効に戻す */
      header[data-testid="stHeader"] {
        background: transparent;
        height: 2.0rem;
        pointer-events: none;
      }
      header[data-testid="stHeader"] button { pointer-events: auto; }

      /* ==== Large Title ==== */
      h3 {
        font-weight: 800;
        font-size: 2.1rem;
        letter-spacing: -0.03em;
        padding-bottom: 0;
      }
      [data-testid="stCaptionContainer"] p { color: #8E8E93; }

      /* ==== セクション見出し ==== */
      .sec-head {
        font-size: 1.02rem;
        font-weight: 700;
        color: #F2F2F7;
        margin: 1.15rem 0 0.45rem 2px;
        letter-spacing: 0.01em;
      }

      /* ==== カード（Inset Grouped） ==== */
      div[data-testid="stVerticalBlockBorderWrapper"] {
        background: #1C1C1E;
        border: none;
        border-radius: 16px;
        padding: 0.9rem 1.1rem;
        margin-bottom: 0.6rem;
      }

      /* ==== 大きな数値タイポグラフィ ==== */
      .stat-label { font-size: 0.82rem; font-weight: 600; margin-bottom: 2px; }
      .stat-num {
        font-size: 2.5rem; font-weight: 800; letter-spacing: -0.03em;
        color: #FFFFFF; line-height: 1.05;
      }
      .stat-unit { font-size: 1.0rem; font-weight: 600; color: #8E8E93; margin-left: 4px; }
      .stat-sub { font-size: 0.85rem; color: #8E8E93; margin-top: 2px; }
      .hl-date { font-size: 0.8rem; color: #8E8E93; margin-bottom: 4px; }
      .hl-text { font-size: 0.98rem; color: #F2F2F7; line-height: 1.55; }

      /* ==== 今日の習慣リスト: iOS流セパレータ ==== */
      .st-key-habit_list { padding: 0.25rem 1.1rem; }
      .st-key-habit_list div[data-testid="stVerticalBlock"] { gap: 0; }
      .st-key-habit_list div[data-testid="stHorizontalBlock"] {
        position: relative; padding: 0.55rem 0;
      }
      .st-key-habit_list div[data-testid="stHorizontalBlock"]::after {
        content: ""; position: absolute; left: 2.2rem; right: 0; bottom: 0;
        height: 1px; background: #38383A;
      }
      .st-key-habit_list div[data-testid="stHorizontalBlock"]:last-child::after { display: none; }

      /* ==== チェックボックスを円形に ==== */
      label[data-baseweb="checkbox"] span:first-of-type {
        border-radius: 50% !important; width: 1.35rem; height: 1.35rem;
      }
      .stCheckbox p { font-size: 1.0rem; }

      /* ==== Expander ====
         アイコンフォントが読み込めない環境では標準アイコンが
         「_arrow_right」等の文字として出てしまうため、完全に隠して
         CSSで自前のシェブロンを描く（文字化け対策） */
      div[data-testid="stExpander"] { margin-bottom: 0.5rem; }
      div[data-testid="stExpander"] details {
        background: #1C1C1E; border: none !important; border-radius: 16px;
      }
      div[data-testid="stExpander"] summary {
        display: flex; align-items: center; padding: 0.85rem 1.1rem;
      }
      div[data-testid="stExpander"] summary p {
        font-weight: 600; font-size: 0.98rem; margin: 0;
      }
      div[data-testid="stExpander"] summary svg,
      div[data-testid="stExpander"] summary span[data-testid="stIconMaterial"],
      div[data-testid="stExpander"] summary [data-testid="stExpanderToggleIcon"] {
        display: none !important;
      }
      div[data-testid="stExpander"] summary::after {
        content: "›";
        margin-left: auto;
        color: #8E8E93;
        font-size: 1.5rem;
        line-height: 1;
        transition: transform 0.2s;
      }
      div[data-testid="stExpander"] details[open] summary::after {
        transform: rotate(90deg);
      }

      /* ==== 上部ナビ（ピル型のボタン3つ） ==== */
      .st-key-navbar {
        background: transparent !important;
        border: none !important;
        padding: 0 !important;
        margin-bottom: 0.5rem !important;
      }
      .st-key-navbar div[data-testid="stHorizontalBlock"] { gap: 0.4rem; }
      .st-key-navbar button {
        border-radius: 16px !important;
        border: none !important;
        background: #1C1C1E !important;
        padding: 4px 0 !important;
        min-height: 34px;
      }
      .st-key-navbar button p { font-size: 0.92rem; font-weight: 600; color: #8E8E93; }
      /* 選択中（type="primary"）のタブ */
      .st-key-navbar button[kind="primary"] { background: rgba(94,129,172,0.45) !important; }
      .st-key-navbar button[kind="primary"] p { color: #FFFFFF; }

      /* ==== その他 ==== */
      hr { border-color: #2A2A2C !important; }
      div[data-testid="stMetric"] {
        background: #1C1C1E; border: none; border-radius: 16px; padding: 14px 18px;
      }
      [data-testid="stSidebar"] { background: #121214; }
      .stProgress > div > div > div > div { background: #5E81AC; border-radius: 3px; }
    </style>
    """,
    unsafe_allow_html=True,
)

# ============================================================
# 3. DB初期化 & フラッシュメッセージ
# ============================================================
db.init_db()

if flash_msg := st.session_state.pop("flash", None):
    st.toast(flash_msg)

# ============================================================
# 4. ログインゲート
# ============================================================
if "user" not in st.session_state:
    st.session_state.user = None


def _set_logged_in(user_id: int, username: str) -> None:
    st.session_state.user = {"id": user_id, "name": username}
    st.session_state.week_offset = 0
    st.session_state.auth_error = None


def do_login() -> None:
    row = db.get_user(st.session_state.login_name)
    if row and auth.verify_password(st.session_state.login_pw, row["password_hash"]):
        _set_logged_in(row["id"], row["username"])
    else:
        st.session_state.auth_error = "ユーザー名またはパスワードが違います"


def do_signup() -> None:
    name = st.session_state.signup_name.strip()
    pw, pw2 = st.session_state.signup_pw, st.session_state.signup_pw2
    if len(name) < 2:
        st.session_state.auth_error = "ユーザー名は2文字以上にしてください"
    elif len(pw) < 8:
        st.session_state.auth_error = "パスワードは8文字以上にしてください"
    elif pw != pw2:
        st.session_state.auth_error = "確認用パスワードが一致しません"
    else:
        uid = db.create_user(name, auth.hash_password(pw))
        if uid is None:
            st.session_state.auth_error = "そのユーザー名はすでに使われています"
        else:
            _set_logged_in(uid, name)
            st.session_state["flash"] = f"ようこそ、{name}さん！"


def do_logout() -> None:
    st.session_state.user = None
    st.session_state.auth_error = None


if st.session_state.user is None:
    st.markdown("### Habit Tracker")
    st.caption("毎日の習慣を、静かに積み上げる ｜ app v1.4")

    tab_login, tab_signup = st.tabs(["ログイン", "新規登録"])
    with tab_login:
        with st.form("login_form"):
            st.text_input("ユーザー名", key="login_name")
            st.text_input("パスワード", type="password", key="login_pw")
            st.form_submit_button("ログイン", width="stretch", on_click=do_login)
    with tab_signup:
        with st.form("signup_form"):
            st.text_input("ユーザー名（2文字以上）", key="signup_name")
            st.text_input("パスワード（8文字以上）", type="password", key="signup_pw")
            st.text_input("パスワード（確認）", type="password", key="signup_pw2")
            st.form_submit_button("アカウントを作成", width="stretch", on_click=do_signup)

    if st.session_state.get("auth_error"):
        st.error(st.session_state.auth_error)

    st.stop()

user_id = st.session_state.user["id"]
user_name = st.session_state.user["name"]

DAYS_JP = ["月", "火", "水", "木", "金", "土", "日"]
today = db.today_jst()
today_iso = today.isoformat()

# ============================================================
# 5. サイドバー（ユーザー名とログアウトのみ）
# ============================================================
with st.sidebar:
    st.markdown(f"**{user_name}**")
    st.button("ログアウト", on_click=do_logout, width="stretch")
    st.caption("app v1.4")

# ============================================================
# 6. 上部ナビゲーション（コンパクトなセグメントバー）
#    画面下の固定バーは邪魔だったため廃止し、ここに集約
# ============================================================
# segmented_control に毎回 default= を渡すと、再実行のたびに選択が
# 初期値へ戻されてしまう（タブが反応しない原因）。
# ボタン + コールバックなら状態が確実に切り替わる。
if "page" not in st.session_state:
    st.session_state.page = "概要"


def go_page(name: str) -> None:
    st.session_state.page = name


with st.container(key="navbar"):
    nav_cols = st.columns(3)
    for col, (nav_key, nav_label) in zip(
        nav_cols,
        [("nav_overview", "概要"), ("nav_records", "記録"), ("nav_settings", "設定")],
    ):
        col.button(
            nav_label,
            key=nav_key,
            width="stretch",
            # 選択中のタブだけ primary（アクセント色）で塗る
            type="primary" if st.session_state.page == nav_label else "secondary",
            on_click=go_page,
            args=(nav_label,),
        )

page = st.session_state.page

# ============================================================
# 7. 共通データ
# ============================================================
habits = db.get_habits(user_id)
dates_by_habit = db.get_check_dates_by_habit(user_id)
streaks = {
    h["id"]: db.calc_current_streak(dates_by_habit.get(h["id"], set()), today)
    for h in habits
}
id_to_name = {h["id"]: h["name"] for h in habits}


def bare(chart):
    """軸・グリッド・外枠を消し、背景を透明にするヘルパー"""
    return chart.configure_view(strokeWidth=0).configure(background="transparent")


def sec_head(text: str) -> None:
    st.markdown(f'<div class="sec-head">{text}</div>', unsafe_allow_html=True)


def big_stat(label: str, color: str, number: str, unit: str, sub: str) -> None:
    st.markdown(
        f'<div class="stat-label" style="color:{color}">{label}</div>'
        f'<div class="stat-num">{number}<span class="stat-unit">{unit}</span></div>'
        f'<div class="stat-sub">{sub}</div>',
        unsafe_allow_html=True,
    )


def ring_chart(pct: float, center: str, color: str):
    """アクティビティリング（達成分だけ色を塗る円弧 + 中央のテキスト）"""
    data = pd.DataFrame(
        {"part": ["done", "rest"], "v": [pct, max(100 - pct, 0)], "o": [0, 1]}
    )
    arc = (
        alt.Chart(data)
        .mark_arc(innerRadius=38, outerRadius=52, cornerRadius=7)
        .encode(
            theta=alt.Theta("v:Q", stack=True),
            order=alt.Order("o:Q"),
            color=alt.Color(
                "part:N",
                scale=alt.Scale(domain=["done", "rest"], range=[color, "#3A3A3C"]),
                legend=None,
            ),
        )
    )
    label = (
        alt.Chart(pd.DataFrame({"t": [center]}))
        .mark_text(color="#FFFFFF", fontSize=15, fontWeight=700)
        .encode(text="t:N")
    )
    return bare(alt.layer(arc, label).properties(height=118))


def area_chart(df: pd.DataFrame, color: str, rgba: str, height: int = 110):
    """下に向かって薄くなるグラデーション付きのエリアチャート"""
    return (
        alt.Chart(df)
        .mark_area(
            interpolate="monotone",
            line={"color": color, "strokeWidth": 2.5},
            color=alt.Gradient(
                gradient="linear",
                stops=[
                    alt.GradientStop(color=f"rgba({rgba},0.02)", offset=0),
                    alt.GradientStop(color=f"rgba({rgba},0.45)", offset=1),
                ],
                x1=1, x2=1, y1=1, y2=0,
            ),
        )
        .encode(
            x=alt.X("date:T", axis=None),
            y=alt.Y("pct:Q", scale=alt.Scale(domain=[0, 100]), axis=None),
        )
        .properties(height=height)
    )


# ============================================================
# 8. 概要ページ
# ============================================================
if page == "概要":
    st.subheader("概要")
    st.caption(f"{today:%Y年%m月%d日}（{DAYS_JP[today.weekday()]}）")

    if not habits:
        st.info("習慣がまだありません。「設定」タブから追加してください。")
    else:
        wk_start = today - datetime.timedelta(days=today.weekday())
        wk_iso = [(wk_start + datetime.timedelta(days=i)).isoformat() for i in range(7)]
        wk_rows = db.get_checks_between(user_id, wk_iso[0], wk_iso[-1])
        wk_count = {iso: 0 for iso in wk_iso}
        for r in wk_rows:
            if r["date"] in wk_count:
                wk_count[r["date"]] += 1
        checked_today = {r["habit_id"] for r in wk_rows if r["date"] == today_iso}
        done = len(checked_today)
        pct_today = round(done / len(habits) * 100)

        # ================= 今日の習慣 =================
        sec_head("今日の習慣")

        def toggle_check(habit_id: int, key: str) -> None:
            uid = st.session_state.user["id"]
            db.set_check(uid, habit_id, db.today_jst().isoformat(), st.session_state[key])

        with st.container(border=True, key="habit_list"):
            for h in habits:
                key = f"chk_{h['id']}"
                # 毎回DBの値で上書きしてから描画する（DBを唯一の真実にする）
                st.session_state[key] = h["id"] in checked_today
                row_l, row_r = st.columns([0.8, 0.2], vertical_alignment="center")
                row_l.checkbox(h["name"], key=key, on_change=toggle_check,
                               args=(h["id"], key))
                streak = streaks[h["id"]]
                row_r.caption(f"{streak}日" if streak > 0 else "–")

        # ================= ピン留め =================
        sec_head("ピン留め")

        # --- 今日の達成: 大きな% + アクティビティリング ---
        with st.container(border=True):
            col_l, col_r = st.columns([0.52, 0.48], vertical_alignment="center")
            with col_l:
                big_stat("今日の達成", NEON["orange"], str(pct_today), "%",
                         f"{done} / {len(habits)} 完了")
            with col_r:
                st.altair_chart(
                    ring_chart(pct_today, f"{done}/{len(habits)}", NEON["orange"]),
                    width="stretch",
                )

        # --- ストリーク: 大きな日数 + 直近14日のエリアチャート ---
        best_id = max(streaks, key=streaks.get)
        best_days = streaks[best_id]
        with st.container(border=True):
            big_stat("ストリーク", NEON["cyan"], str(best_days), "日連続",
                     id_to_name[best_id] if best_days > 0 else "今日から始めよう")
            s14 = today - datetime.timedelta(days=13)
            cnt14 = db.get_daily_counts(user_id, s14.isoformat(), today_iso)
            line14 = pd.DataFrame({"date": pd.date_range(s14, today)})
            line14["pct"] = (
                line14["date"].dt.strftime("%Y-%m-%d").map(cnt14).fillna(0)
                / len(habits) * 100
            ).clip(upper=100)
            st.altair_chart(
                bare(area_chart(line14, NEON["cyan"], "100,210,255")), width="stretch"
            )

        # ================= トレンド =================
        sec_head("トレンド")
        with st.container(border=True):
            s28 = today - datetime.timedelta(days=27)
            cnt28 = db.get_daily_counts(user_id, s28.isoformat(), today_iso)
            trend = pd.DataFrame({"date": pd.date_range(s28, today)})
            trend["pct"] = (
                trend["date"].dt.strftime("%Y-%m-%d").map(cnt28).fillna(0)
                / len(habits) * 100
            ).clip(upper=100)
            avg = trend["pct"].mean()

            big_stat("達成率・過去4週間", NEON["pink"], f"{avg:.0f}", "%",
                     "横の太い線が平均値")
            avg_rule = (
                alt.Chart(pd.DataFrame({"y": [avg]}))
                .mark_rule(strokeWidth=3, color="#EBEBF5", opacity=0.5)
                .encode(y=alt.Y("y:Q", scale=alt.Scale(domain=[0, 100]), axis=None))
            )
            st.altair_chart(
                bare(
                    alt.layer(
                        area_chart(trend, NEON["pink"], "255,55,95", height=150),
                        avg_rule,
                    )
                ),
                width="stretch",
            )

        # ================= ハイライト =================
        sec_head("ハイライト")

        j7 = db.get_journals_between(
            user_id, (today - datetime.timedelta(days=6)).isoformat(), today_iso
        )
        with st.container(border=True):
            if j7:
                latest_iso = max(j7)
                d = datetime.date.fromisoformat(latest_iso)
                st.markdown(
                    f'<div class="stat-label" style="color:{NEON["green"]}">ジャーナル</div>'
                    f'<div class="hl-date">{d.month}月{d.day}日（{DAYS_JP[d.weekday()]}）</div>'
                    f'<div class="hl-text">{j7[latest_iso]}</div>',
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    f'<div class="stat-label" style="color:{NEON["green"]}">ジャーナル</div>'
                    '<div class="hl-text" style="color:#8E8E93">'
                    "今週の記録はまだありません。「記録」タブから書けます</div>",
                    unsafe_allow_html=True,
                )

        wk_actual = {h["id"]: 0 for h in habits}
        for r in wk_rows:
            if r["habit_id"] in wk_actual:
                wk_actual[r["habit_id"]] += 1
        top = max(
            habits,
            key=lambda h: (wk_actual[h["id"]] / h["goal_per_week"], wk_actual[h["id"]]),
        )
        with st.container(border=True):
            big_stat("今週のトップ習慣", NEON["green"],
                     str(wk_actual[top["id"]]), f"/{top['goal_per_week']}回",
                     top["name"])

# ============================================================
# 9. 記録ページ
# ============================================================
elif page == "記録":
    st.subheader("記録")

    if not habits:
        st.info("習慣がまだありません。「設定」タブから追加してください。")
    else:
        if "week_offset" not in st.session_state:
            st.session_state.week_offset = 0

        def move_week(delta: int) -> None:
            st.session_state.week_offset += delta

        def go_this_week() -> None:
            st.session_state.week_offset = 0

        week_start = (
            today
            - datetime.timedelta(days=today.weekday())
            + datetime.timedelta(weeks=st.session_state.week_offset)
        )
        week_dates = [week_start + datetime.timedelta(days=i) for i in range(7)]
        week_iso = [d.isoformat() for d in week_dates]
        col_labels = {
            iso: f"{DAYS_JP[d.weekday()]} {d.day}"
            for iso, d in zip(week_iso, week_dates)
        }

        habit_names = [h["name"] for h in habits]
        name_to_id = {h["name"]: h["id"] for h in habits}
        goals = pd.Series({h["name"]: h["goal_per_week"] for h in habits})
        categories = pd.Series({h["name"]: h["category"] for h in habits})

        base_df = pd.DataFrame(False, index=habit_names, columns=week_iso)
        for row in db.get_checks_between(user_id, week_iso[0], week_iso[-1]):
            habit_name = id_to_name.get(row["habit_id"])
            if habit_name is not None:
                base_df.loc[habit_name, row["date"]] = True

        journals = db.get_journals_between(user_id, week_iso[0], week_iso[-1])

        with st.expander("今週の記録"):
            st.caption(
                f"{week_start:%Y/%m/%d}（月）〜 {week_dates[-1]:%m/%d}（日）"
                " ｜ セルをタップすると保存されます"
            )
            b1, b2, b3 = st.columns(3)
            b1.button("前の週", on_click=move_week, args=(-1,), width="stretch")
            b2.button("今週", on_click=go_this_week, width="stretch")
            b3.button("次の週", on_click=move_week, args=(1,), width="stretch")

            edited_df = st.data_editor(
                base_df,
                column_config={
                    iso: st.column_config.CheckboxColumn(col_labels[iso], default=False)
                    for iso in week_iso
                },
                width="stretch",
                key=f"matrix_{user_id}_{week_iso[0]}_{len(habits)}",
            )

            changed = edited_df != base_df
            if changed.any().any():
                for name in changed.index:
                    for iso in changed.columns:
                        if changed.loc[name, iso]:
                            db.set_check(
                                user_id, name_to_id[name], iso,
                                bool(edited_df.loc[name, iso]),
                            )

        habit_actual = edited_df.sum(axis=1)
        daily_percent = edited_df.mean(axis=0) * 100

        analysis_df = pd.DataFrame(
            {
                "Category": categories,
                "Goal": goals,
                "Actual": habit_actual,
                "Left": (goals - habit_actual).clip(lower=0),
                "Progress": (habit_actual / goals * 100).clip(upper=100).round(0).astype(int),
                "Streak": pd.Series(
                    {name: streaks[name_to_id[name]] for name in habit_names}
                ),
            }
        )

        with st.expander("統計"):
            m1, m2 = st.columns(2)
            if st.session_state.week_offset == 0:
                t_idx = today.weekday()
                delta = None
                if t_idx > 0:
                    diff = daily_percent.iloc[t_idx] - daily_percent.iloc[t_idx - 1]
                    delta = f"{diff:+.0f} %（前日比）"
                m1.metric(
                    f"今日（{DAYS_JP[t_idx]}）の達成率",
                    f"{daily_percent.iloc[t_idx]:.0f} %", delta,
                )
            else:
                m1.metric("この週の平均達成率", f"{daily_percent.mean():.0f} %")

            best_id = max(streaks, key=streaks.get) if streaks else None
            if best_id and streaks[best_id] > 0:
                m2.metric("最長ストリーク", f"{streaks[best_id]}日連続",
                          id_to_name[best_id], delta_color="off")
            else:
                m2.metric("最長ストリーク", "0日", "今日から始めよう", delta_color="off")

            st.markdown("**日別の達成率**")
            labels_ordered = [col_labels[iso] for iso in week_iso]
            daily_df = pd.DataFrame(
                {"曜日": labels_ordered, "達成率": daily_percent.values}
            )
            bar = (
                alt.Chart(daily_df)
                .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, color=ACCENT)
                .encode(
                    x=alt.X("曜日", sort=labels_ordered,
                            axis=alt.Axis(labelAngle=0), title=None),
                    y=alt.Y("達成率", scale=alt.Scale(domain=[0, 100]),
                            title="達成率 (%)"),
                    tooltip=["曜日", alt.Tooltip("達成率", format=".0f")],
                )
                .properties(height=220)
            )
            st.altair_chart(bar, width="stretch")

            st.markdown("**アクティビティ・ヒートマップ**")
            period = st.segmented_control(
                "表示期間", ["30日", "90日", "180日"], default="90日", key="heat_period"
            ) or "90日"
            period_days = {"30日": 30, "90日": 90, "180日": 180}[period]
            heat_start = today - datetime.timedelta(days=period_days - 1)

            counts = db.get_daily_counts(user_id, heat_start.isoformat(), today_iso)
            heat = pd.DataFrame({"date": pd.date_range(heat_start, today)})
            heat["count"] = (
                heat["date"].dt.strftime("%Y-%m-%d").map(counts).fillna(0).astype(int)
            )
            heat["rate"] = (heat["count"] / len(habits) * 100).clip(upper=100).round(0)
            heat["weekday"] = heat["date"].dt.weekday
            heat["曜日"] = heat["weekday"].map(lambda i: DAYS_JP[i])
            heat["week_start"] = heat["date"] - pd.to_timedelta(heat["weekday"], unit="D")
            heat["週"] = heat["week_start"].apply(lambda d: f"{d.month}/{d.day}")
            heat["日付"] = heat["date"].apply(lambda d: f"{d.month}/{d.day}")
            week_order = list(dict.fromkeys(heat["週"]))

            heatmap = (
                alt.Chart(heat)
                .mark_rect(cornerRadius=3, stroke="#000000", strokeWidth=2)
                .encode(
                    x=alt.X("週:O", sort=week_order, title=None,
                            axis=alt.Axis(labelAngle=0, labelOverlap="greedy")),
                    y=alt.Y("曜日:O", sort=DAYS_JP, title=None),
                    color=alt.Color(
                        "rate:Q",
                        scale=alt.Scale(domain=[0, 100], range=["#1C1C1E", ACCENT]),
                        legend=alt.Legend(title="達成率(%)"),
                    ),
                    tooltip=[
                        alt.Tooltip("日付:N"), alt.Tooltip("曜日:N"),
                        alt.Tooltip("count:Q", title="チェック数"),
                        alt.Tooltip("rate:Q", title="達成率(%)"),
                    ],
                )
                .properties(height=200)
            )
            st.altair_chart(heatmap, width="stretch")

            st.markdown("**詳細分析（表示中の週）**")
            st.dataframe(
                analysis_df.reset_index(names="Habit"),
                hide_index=True,
                width="stretch",
                column_config={
                    "Habit": st.column_config.TextColumn("Habit", width="large"),
                    "Category": st.column_config.TextColumn("カテゴリ"),
                    "Goal": st.column_config.NumberColumn("Goal"),
                    "Actual": st.column_config.NumberColumn("Actual"),
                    "Left": st.column_config.NumberColumn("Left"),
                    "Progress": st.column_config.ProgressColumn(
                        "Progress %", min_value=0, max_value=100, format="%d%%"
                    ),
                    "Streak": st.column_config.NumberColumn("Streak", format="%d日"),
                },
            )

            st.markdown("**トップ習慣**")
            ranking = analysis_df.sort_values("Progress", ascending=False).head(10)
            for i, (habit, row) in enumerate(ranking.iterrows()):
                streak_text = (
                    f"｜{int(row['Streak'])}日連続" if row["Streak"] > 0 else ""
                )
                st.markdown(
                    f"{i + 1}. **{habit}** — {row['Progress']}%"
                    f"（{int(row['Actual'])}/{int(row['Goal'])}回）{streak_text}"
                )
                st.progress(min(row["Progress"] / 100, 1.0))

            st.markdown("**カテゴリバランス（表示中の週）**")
            cat_stats = (
                analysis_df.groupby("Category")[["Actual", "Goal"]].sum().reset_index()
            )
            cat_stats = cat_stats[cat_stats["Actual"] > 0]
            if cat_stats.empty:
                st.caption("この週はまだチェックがありません")
            else:
                total = cat_stats["Actual"].sum()
                cat_stats["構成比"] = (cat_stats["Actual"] / total * 100).round(0).astype(int)
                cat_stats["達成率"] = (
                    (cat_stats["Actual"] / cat_stats["Goal"] * 100)
                    .clip(upper=100).round(0).astype(int)
                )
                present = cat_stats["Category"].tolist()
                donut = (
                    alt.Chart(cat_stats)
                    .mark_arc(innerRadius=55, cornerRadius=4)
                    .encode(
                        theta=alt.Theta("Actual", type="quantitative"),
                        color=alt.Color(
                            "Category",
                            scale=alt.Scale(
                                domain=present,
                                range=[CATEGORY_COLORS.get(c, "#4C566A") for c in present],
                            ),
                            legend=alt.Legend(title=None, orient="bottom"),
                        ),
                        tooltip=[
                            alt.Tooltip("Category", title="カテゴリ"),
                            alt.Tooltip("Actual", title="回数"),
                            alt.Tooltip("構成比", title="構成比(%)"),
                        ],
                    )
                    .properties(height=240)
                )
                st.altair_chart(donut, width="stretch")

        with st.expander("ジャーナル"):

            def day_label(iso: str) -> str:
                label = col_labels[iso]
                return f"{label} •" if journals.get(iso) else label

            default_idx = today.weekday() if st.session_state.week_offset == 0 else 0
            sel_iso = st.selectbox(
                "日付を選択", week_iso, index=default_idx, format_func=day_label,
                key=f"jday_{user_id}_{week_iso[0]}",
            )
            memo = st.text_area(
                "メモ",
                value=journals.get(sel_iso, ""),
                key=f"journal_{user_id}_{sel_iso}",
                height=100,
                placeholder="例: 今日は良いリリックが書けた",
            )
            if st.button("メモを保存", key=f"save_{user_id}_{sel_iso}"):
                db.set_journal(user_id, sel_iso, memo)
                st.session_state["flash"] = "メモを保存しました"
                st.rerun()

        with st.expander("週間レポート"):
            st.caption("右上のコピーアイコンでそのままnote等に貼り付けられます")
            report_md = report.build_weekly_report(
                week_dates, analysis_df, daily_percent, journals
            )
            st.code(report_md, language="markdown")
            st.download_button(
                "Markdownファイルをダウンロード",
                data=report_md,
                file_name=f"habit_report_{week_start:%Y%m%d}.md",
                mime="text/markdown",
                key="dl_report",
            )

# ============================================================
# 10. 設定ページ
#     習慣ごとにカードを開いてその場で編集する形式（選択の手間なし）
# ============================================================
else:
    st.subheader("設定")
    st.caption("習慣をタップして編集・削除。下から新しい習慣を追加できます")

    if not habits:
        st.info("表示中の習慣がありません。下のフォームから追加してください。")

    for h in habits:
        hid = h["id"]
        # 見出しに現状（カテゴリ・目標）を出しておくと、開かなくても把握できる
        with st.expander(f"{h['name']}　　{h['category']} ・ 週{h['goal_per_week']}回"):
            with st.form(f"edit_form_{hid}"):
                edit_name = st.text_input("名前", value=h["name"], key=f"e_name_{hid}")
                c1, c2 = st.columns(2)
                cat_index = (
                    db.CATEGORIES.index(h["category"])
                    if h["category"] in db.CATEGORIES
                    else len(db.CATEGORIES) - 1
                )
                edit_cat = c1.selectbox(
                    "カテゴリ", db.CATEGORIES, index=cat_index, key=f"e_cat_{hid}"
                )
                edit_goal = c2.number_input(
                    "週の目標回数", min_value=1, max_value=7,
                    value=int(h["goal_per_week"]), key=f"e_goal_{hid}",
                )
                if st.form_submit_button("保存", width="stretch"):
                    if not edit_name.strip():
                        st.warning("名前を入力してください")
                    elif db.update_habit(user_id, hid, edit_name, edit_cat, int(edit_goal)):
                        st.session_state["flash"] = "変更を保存しました"
                        st.rerun()
                    else:
                        st.warning("同じ名前の習慣がすでに登録されています")

            d1, d2 = st.columns(2)
            if d1.button(
                "アーカイブ", key=f"arc_{hid}", width="stretch",
                help="画面から隠すだけで、過去のチェック記録は残ります。あとで復元できます",
            ):
                db.archive_habit(user_id, hid)
                st.session_state["flash"] = f"「{h['name']}」をアーカイブしました"
                st.rerun()
            confirmed = d2.checkbox("完全に削除する", key=f"confirm_del_{user_id}_{hid}")
            if d2.button("削除", key=f"del_{hid}", width="stretch", disabled=not confirmed):
                db.delete_habit(user_id, hid)
                st.session_state["flash"] = f"「{h['name']}」を削除しました"
                st.rerun()

    with st.expander("新しい習慣を追加"):
        with st.form("add_habit_form", clear_on_submit=True):
            new_name = st.text_input("名前", placeholder="例: 読書 30分", key="add_name")
            a1, a2 = st.columns(2)
            new_cat = a1.selectbox("カテゴリ", db.CATEGORIES, key="add_cat")
            new_goal = a2.number_input(
                "週の目標回数", min_value=1, max_value=7, value=5, key="add_goal"
            )
            if st.form_submit_button("追加する", width="stretch"):
                if not new_name.strip():
                    st.warning("名前を入力してください")
                elif db.add_habit(user_id, new_name, int(new_goal), new_cat):
                    st.session_state["flash"] = f"「{new_name.strip()}」を追加しました"
                    st.rerun()
                else:
                    st.warning("同じ名前の習慣がすでに登録されています")

    archived = db.get_archived_habits(user_id)
    if archived:
        with st.expander(f"アーカイブ済み（{len(archived)}件）"):
            for a in archived:
                r1, r2 = st.columns([0.7, 0.3], vertical_alignment="center")
                r1.write(a["name"])
                if r2.button("復元", key=f"res_{a['id']}", width="stretch"):
                    db.restore_habit(user_id, a["id"])
                    st.session_state["flash"] = f"「{a['name']}」を復元しました"
                    st.rerun()