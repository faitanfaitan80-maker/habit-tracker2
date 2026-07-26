"""
Habit Tracker — v0.8 ミニマルUI（Supabase版）

デザイン方針:
- ライトモード / モノトーン + アクセント1色（#3366FF）
- メイン画面は「本日の習慣」のチェックリストだけ。1行に1習慣
- 週の記録・統計・ジャーナル・レポートは折りたたみ（expander）へ
- サイドバーはユーザー名 / ログアウト / ページ切替のみ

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
# 1. ページ設定 & ミニマルテーマ
# ============================================================
st.set_page_config(
    page_title="Habit Tracker",
    page_icon="✅",
    layout="centered",              # 1カラム前提の中央寄せレイアウト
    initial_sidebar_state="expanded",
)

ACCENT = "#3366FF"  # アクセントはこの1色だけ（.streamlit/config.toml と揃える）

# カテゴリ色もアクセントの濃淡＋グレーに統一（モノトーン+1色の原則を守る）
CATEGORY_COLORS = {
    "プログラミング": "#3366FF",
    "クリエイティブ": "#7A96FF",
    "アルバイト": "#B3C2FF",
    "健康": "#64748B",
    "その他": "#A9B4C0",
}

st.markdown(
    """
    <style>
      /* 余白を広く・幅を絞って、圧迫感のない1カラムに */
      .block-container {
        max-width: 720px;
        padding-top: 3.2rem;
        padding-bottom: 5rem;
      }
      /* 見出しは細め・クリーンに */
      h1, h2, h3 { font-weight: 500; letter-spacing: 0.01em; }
      /* 区切り線はごく薄いグレーに */
      hr { border-color: #ECEEF1 !important; }
      /* メトリクスは白ベースの淡いカード */
      div[data-testid="stMetric"] {
        background: #F7F8FA;
        border: 1px solid #E7EAEE;
        border-radius: 12px;
        padding: 14px 18px;
      }
      /* サイドバーもわずかにトーンを落とすだけ */
      [data-testid="stSidebar"] { background: #FAFBFC; }
    </style>
    """,
    unsafe_allow_html=True,
)

# ============================================================
# 2. DB初期化 & フラッシュメッセージ
# ============================================================
db.init_db()

if flash_msg := st.session_state.pop("flash", None):
    st.toast(flash_msg, icon="✅")

# ============================================================
# 3. ログインゲート（コールバック方式・v0.7と同一ロジック）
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
    st.markdown("### ✅ Habit Tracker")
    st.caption("毎日の習慣を、静かに積み上げる ｜ app v0.8")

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
today = db.today_jst()  # サーバーがUTCでも日本時間で「今日」を判定する
today_iso = today.isoformat()

# ============================================================
# 4. サイドバー：ユーザー情報・ログアウト・ページ切替のみ
# ============================================================
with st.sidebar:
    st.markdown(f"**👤 {user_name}**")
    st.button("ログアウト", on_click=do_logout, width="stretch")
    st.divider()
    page = st.radio(
        "ページ",
        ["✅ 今日", "⚙️ 設定"],
        key="nav_page",
        label_visibility="collapsed",
    )
    st.caption("app v0.8")

# ============================================================
# 5. 共通データの読み込み
# ============================================================
habits = db.get_habits(user_id)
dates_by_habit = db.get_check_dates_by_habit(user_id)
streaks = {
    h["id"]: db.calc_current_streak(dates_by_habit.get(h["id"], set()), today)
    for h in habits
}

# ============================================================
# 6. ⚙️ 設定ページ（習慣の追加・編集・アーカイブ・削除・復元）
# ============================================================
if page == "⚙️ 設定":
    st.subheader("設定")
    st.caption("習慣の追加・編集・アーカイブ・削除")

    if habits:
        habit_names = [h["name"] for h in habits]
        target_name = st.selectbox(
            "対象の習慣", habit_names, key=f"mgmt_target_{user_id}"
        )
        target = next(h for h in habits if h["name"] == target_name)
        tid = target["id"]

        with st.form(f"edit_form_{tid}"):
            st.markdown("**編集**")
            edit_name = st.text_input("習慣の名前", value=target["name"], key=f"e_name_{tid}")
            cat_index = (
                db.CATEGORIES.index(target["category"])
                if target["category"] in db.CATEGORIES
                else len(db.CATEGORIES) - 1
            )
            edit_cat = st.selectbox("カテゴリ", db.CATEGORIES, index=cat_index, key=f"e_cat_{tid}")
            edit_goal = st.number_input(
                "週の目標回数", min_value=1, max_value=7,
                value=int(target["goal_per_week"]), key=f"e_goal_{tid}",
            )
            if st.form_submit_button("変更を保存"):
                if not edit_name.strip():
                    st.warning("習慣の名前を入力してください")
                elif db.update_habit(user_id, tid, edit_name, edit_cat, int(edit_goal)):
                    st.session_state["flash"] = "変更を保存しました"
                    st.rerun()
                else:
                    st.warning("同じ名前の習慣がすでに登録されています")

        st.markdown("**削除**")
        del_left, del_right = st.columns(2)
        with del_left:
            if st.button(
                "アーカイブ（非表示にする）", width="stretch",
                help="画面から隠すだけで、過去のチェック記録は保持されます。あとで復元できます",
            ):
                db.archive_habit(user_id, tid)
                st.session_state["flash"] = f"「{target_name}」をアーカイブしました"
                st.rerun()
        with del_right:
            confirmed = st.checkbox(
                "チェック記録ごと完全に削除する（復元不可）",
                key=f"confirm_del_{user_id}_{tid}",
            )
            if st.button("完全に削除", width="stretch", disabled=not confirmed):
                db.delete_habit(user_id, tid)
                st.session_state["flash"] = f"「{target_name}」を完全に削除しました"
                st.rerun()
    else:
        st.info("表示中の習慣がありません。下のフォームから追加してください。")

    archived = db.get_archived_habits(user_id)
    if archived:
        st.divider()
        st.markdown("**アーカイブ済みの復元**")
        archived_map = {a["name"]: a["id"] for a in archived}
        restore_name = st.selectbox(
            "復元する習慣", list(archived_map), key=f"restore_target_{user_id}"
        )
        if st.button("復元する"):
            db.restore_habit(user_id, archived_map[restore_name])
            st.session_state["flash"] = f"「{restore_name}」を復元しました"
            st.rerun()

    st.divider()
    with st.form("add_habit_form", clear_on_submit=True):
        st.markdown("**新しい習慣を追加**")
        new_name = st.text_input("習慣の名前", placeholder="例: 読書 30分", key="add_name")
        new_cat = st.selectbox("カテゴリ", db.CATEGORIES, key="add_cat")
        new_goal = st.number_input("週の目標回数", min_value=1, max_value=7, value=5, key="add_goal")
        if st.form_submit_button("追加する"):
            if not new_name.strip():
                st.warning("習慣の名前を入力してください")
            elif db.add_habit(user_id, new_name, int(new_goal), new_cat):
                st.session_state["flash"] = f"「{new_name.strip()}」を追加しました"
                st.rerun()
            else:
                st.warning("同じ名前の習慣がすでに登録されています")

    st.stop()  # 設定ページはここまで

# ============================================================
# 7. ✅ 今日ページ：本日の習慣チェックリスト（メイン画面）
# ============================================================
st.subheader("本日の習慣")
st.caption(f"{today:%Y年%m月%d日}（{DAYS_JP[today.weekday()]}）")

if not habits:
    st.info("習慣がまだありません。サイドバーの「⚙️ 設定」から追加してください。")
    st.stop()

# 今日チェック済みの習慣idの集合
checked_today = {
    r["habit_id"] for r in db.get_checks_between(user_id, today_iso, today_iso)
}
done = len(checked_today)
st.progress(done / len(habits))
st.caption(f"{done} / {len(habits)} 完了")
st.write("")


def toggle_check(habit_id: int, key: str) -> None:
    """チェックボックスの変更をそのままDBへ書き込むコールバック"""
    uid = st.session_state.user["id"]
    db.set_check(uid, habit_id, db.today_jst().isoformat(), st.session_state[key])


# 1行に1習慣: ［チェックボックス＋習慣名］────────［🔥 ストリーク］
for h in habits:
    key = f"chk_{h['id']}"
    # 毎回DBの値で上書きしてから描画する（DBを唯一の真実にする）
    # → 「今週の記録」の表から今日のセルを変更しても、この行と食い違わない
    st.session_state[key] = h["id"] in checked_today
    row_l, row_r = st.columns([0.82, 0.18], vertical_alignment="center")
    row_l.checkbox(h["name"], key=key, on_change=toggle_check, args=(h["id"], key))
    streak = streaks[h["id"]]
    row_r.caption(f"🔥 {streak}日" if streak > 0 else "–")

st.write("")
st.write("")

# ============================================================
# 8. 週データの準備（以降の折りたたみセクションで共用）
# ============================================================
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
    iso: f"{DAYS_JP[d.weekday()]} {d.day}" for iso, d in zip(week_iso, week_dates)
}

habit_names = [h["name"] for h in habits]
name_to_id = {h["name"]: h["id"] for h in habits}
id_to_name = {h["id"]: h["name"] for h in habits}
goals = pd.Series({h["name"]: h["goal_per_week"] for h in habits})
categories = pd.Series({h["name"]: h["category"] for h in habits})

base_df = pd.DataFrame(False, index=habit_names, columns=week_iso)
for row in db.get_checks_between(user_id, week_iso[0], week_iso[-1]):
    habit_name = id_to_name.get(row["habit_id"])
    if habit_name is not None:
        base_df.loc[habit_name, row["date"]] = True

journals = db.get_journals_between(user_id, week_iso[0], week_iso[-1])

# ============================================================
# 9. 📅 今週の記録（折りたたみ）
# ============================================================
with st.expander("📅 今週の記録"):
    st.caption(
        f"{week_start:%Y/%m/%d}（月）〜 {week_dates[-1]:%m/%d}（日）"
        " ｜ セルをクリックすると保存されます"
    )
    b1, b2, b3 = st.columns(3)
    b1.button("◀ 前の週", on_click=move_week, args=(-1,), width="stretch")
    b2.button("今週", on_click=go_this_week, width="stretch")
    b3.button("次の週 ▶", on_click=move_week, args=(1,), width="stretch")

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
                        user_id, name_to_id[name], iso, bool(edited_df.loc[name, iso])
                    )

# ---- 表示週の統計（編集後の表が最新状態） ----
habit_actual = edited_df.sum(axis=1)
daily_percent = edited_df.mean(axis=0) * 100

analysis_df = pd.DataFrame(
    {
        "Category": categories,
        "Goal": goals,
        "Actual": habit_actual,
        "Left": (goals - habit_actual).clip(lower=0),
        "Progress": (habit_actual / goals * 100).clip(upper=100).round(0).astype(int),
        "Streak": pd.Series({name: streaks[name_to_id[name]] for name in habit_names}),
    }
)

# ============================================================
# 10. 📊 統計（折りたたみ）
# ============================================================
with st.expander("📊 統計"):
    m1, m2 = st.columns(2)
    if st.session_state.week_offset == 0:
        t_idx = today.weekday()
        delta = None
        if t_idx > 0:
            diff = daily_percent.iloc[t_idx] - daily_percent.iloc[t_idx - 1]
            delta = f"{diff:+.0f} %（前日比）"
        m1.metric(f"今日（{DAYS_JP[t_idx]}）の達成率", f"{daily_percent.iloc[t_idx]:.0f} %", delta)
    else:
        m1.metric("この週の平均達成率", f"{daily_percent.mean():.0f} %")

    best_id = max(streaks, key=streaks.get) if streaks else None
    if best_id and streaks[best_id] > 0:
        m2.metric("最長ストリーク", f"{streaks[best_id]}日連続", id_to_name[best_id], delta_color="off")
    else:
        m2.metric("最長ストリーク", "0日", "今日から始めよう", delta_color="off")

    # --- 日別達成率 ---
    st.markdown("**日別の達成率**")
    labels_ordered = [col_labels[iso] for iso in week_iso]
    daily_df = pd.DataFrame({"曜日": labels_ordered, "達成率": daily_percent.values})
    bar = (
        alt.Chart(daily_df)
        .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, color=ACCENT)
        .encode(
            x=alt.X("曜日", sort=labels_ordered, axis=alt.Axis(labelAngle=0), title=None),
            y=alt.Y("達成率", scale=alt.Scale(domain=[0, 100]), title="達成率 (%)"),
            tooltip=["曜日", alt.Tooltip("達成率", format=".0f")],
        )
        .properties(height=220)
    )
    st.altair_chart(bar, width="stretch")

    # --- アクティビティ・ヒートマップ ---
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
        .mark_rect(cornerRadius=3, stroke="#FFFFFF", strokeWidth=2)
        .encode(
            x=alt.X("週:O", sort=week_order, title=None,
                    axis=alt.Axis(labelAngle=0, labelOverlap="greedy")),
            y=alt.Y("曜日:O", sort=DAYS_JP, title=None),
            color=alt.Color(
                "rate:Q",
                scale=alt.Scale(domain=[0, 100], range=["#EEF1F5", ACCENT]),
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

    # --- 詳細分析テーブル ---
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
            "Streak": st.column_config.NumberColumn("🔥 Streak", format="%d日"),
        },
    )

    # --- トップ習慣 ---
    st.markdown("**トップ習慣**")
    ranking = analysis_df.sort_values("Progress", ascending=False).head(10)
    for i, (habit, row) in enumerate(ranking.iterrows()):
        streak_text = f"｜🔥 {int(row['Streak'])}日" if row["Streak"] > 0 else ""
        st.markdown(
            f"{i + 1}. **{habit}** — {row['Progress']}%"
            f"（{int(row['Actual'])}/{int(row['Goal'])}回）{streak_text}"
        )
        st.progress(min(row["Progress"] / 100, 1.0))

    # --- カテゴリバランス ---
    st.markdown("**カテゴリバランス（表示中の週）**")
    cat_stats = analysis_df.groupby("Category")[["Actual", "Goal"]].sum().reset_index()
    cat_stats = cat_stats[cat_stats["Actual"] > 0]
    if cat_stats.empty:
        st.caption("この週はまだチェックがありません")
    else:
        total = cat_stats["Actual"].sum()
        cat_stats["構成比"] = (cat_stats["Actual"] / total * 100).round(0).astype(int)
        cat_stats["達成率"] = (
            (cat_stats["Actual"] / cat_stats["Goal"] * 100).clip(upper=100).round(0).astype(int)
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
                        range=[CATEGORY_COLORS.get(c, "#A9B4C0") for c in present],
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

# ============================================================
# 11. 📝 ジャーナル（折りたたみ）
# ============================================================
with st.expander("📝 ジャーナル"):

    def day_label(iso: str) -> str:
        label = col_labels[iso]
        return f"{label} 📝" if journals.get(iso) else label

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

# ============================================================
# 12. 📋 週間レポート（折りたたみ）
# ============================================================
with st.expander("📋 週間レポート"):
    st.caption("右上のコピーアイコンでそのままnote等に貼り付けられます")
    report_md = report.build_weekly_report(week_dates, analysis_df, daily_percent, journals)
    st.code(report_md, language="markdown")
    st.download_button(
        "Markdownファイルをダウンロード",
        data=report_md,
        file_name=f"habit_report_{week_start:%Y%m%d}.md",
        mime="text/markdown",
        key="dl_report",
    )
