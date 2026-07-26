"""
db.py — PostgreSQL (Supabase) データベース操作モジュール（v0.7）

【v0.6(SQLite)からの移行ポイント】
- 接続先が habits.db → Supabase(PostgreSQL) になった
  接続文字列は .streamlit/secrets.toml の [postgres] url から読む
- 関数名・引数・戻り値の意味はSQLite版と完全互換
  → app.py / report.py / auth.py は変更不要（today取得の1行を除く）
- プレースホルダー: ? → %s
- id採番: lastrowid → INSERT ... RETURNING id
- INSERT OR IGNORE → ON CONFLICT ... DO NOTHING
- 重複エラー: sqlite3.IntegrityError → psycopg.errors.UniqueViolation
- 日付: DATE型の返り値は datetime.date になるため、
  既存コードとの互換のためISO文字列('YYYY-MM-DD')へ変換して返す

【接続プーリング（今回の重要ポイント）】
SQLiteはローカルファイルなので毎回接続してもタダ同然だったが、
Supabaseはインターネット越し。毎回TLS接続をやり直すと1クエリごとに
数百msかかってしまう。そこで ConnectionPool で接続を使い回す。
モジュール内のグローバル変数はStreamlitの再実行をまたいで生き続けるので、
プールはプロセスにつき1つだけ作られる。
"""

import datetime
from zoneinfo import ZoneInfo

import psycopg
import streamlit as st
from psycopg import errors
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

# テストなどで接続先を差し替えたい場合はここに接続文字列を代入する
# （Noneのままなら st.secrets["postgres"]["url"] を使う）
DATABASE_URL: str | None = None

# 最初のユーザー登録時（習慣ゼロの場合）にデモ履歴を投入するか
SEED_DEMO_DATA = True

CATEGORIES = ["プログラミング", "クリエイティブ", "アルバイト", "健康", "その他"]

DEFAULT_HABITS = {
    "Wake up at 05:00": (7, "健康"),
    "Python・プログラミング学習": (5, "プログラミング"),
    "焼肉屋のシフト・準備": (4, "アルバイト"),
    "リリック制作・ビートメイキング": (3, "クリエイティブ"),
    "YouTube / noteのコンテンツ作成": (3, "クリエイティブ"),
    "筋トレ (Gym)": (4, "健康"),
}

DEMO_CHECK_OFFSETS = {
    "Wake up at 05:00": list(range(0, 12)) + [d for d in range(12, 70) if d % 7 not in (5, 2)],
    "Python・プログラミング学習": list(range(1, 6)) + [d for d in range(6, 70) if d % 7 in (0, 2, 3, 5)],
    "焼肉屋のシフト・準備": [d for d in range(1, 70) if d % 7 in (1, 2, 4, 5)],
    "リリック制作・ビートメイキング": [d for d in range(2, 70) if d % 7 in (0, 2, 5)],
    "YouTube / noteのコンテンツ作成": [d for d in range(1, 70) if d % 7 in (1, 3, 6)],
    "筋トレ (Gym)": [d for d in range(1, 70) if d % 7 in (0, 1, 3, 5)],
}

# ============================================================
# 日本時間の「今日」
# Streamlit Community CloudのサーバーはUTCで動くため、
# datetime.date.today() だと日本の朝9時まで「昨日」になってしまう。
# 必ずこの関数でJST基準の今日を取得する。
# ============================================================
JST = ZoneInfo("Asia/Tokyo")


def today_jst() -> datetime.date:
    """日本時間（Asia/Tokyo）での今日の日付を返す。"""
    return datetime.datetime.now(JST).date()


# ============================================================
# 接続プール（プロセスに1つだけ作る）
# ============================================================
_pool: ConnectionPool | None = None


def _get_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        url = DATABASE_URL or st.secrets["postgres"]["url"]
        _pool = ConnectionPool(
            url,
            min_size=1,
            max_size=4,
            kwargs={"row_factory": dict_row},  # 結果を row["列名"] で取り出せるように
            open=True,
        )
    return _pool


# --- 使い方メモ ---------------------------------------------------
#   with _get_pool().connection() as conn:
#       conn.execute("... %s ...", (値,))
#
#   withブロックを抜けるとき: 成功→commit / 例外→rollback、
#   そして接続はcloseされずプールへ返却され、次のクエリで再利用される
# -----------------------------------------------------------------

_SCHEMA_READY = False  # プロセス内で1回だけスキーマ確認するためのフラグ


def init_db() -> None:
    """テーブルが無ければ作成する（supabase_schema.sqlと同内容）。

    Supabase側でスキーマ実行済みなら何もしないのと同じだが、
    まっさらなDBに対しても自己修復できるよう残してある。
    ネットワーク越しのDDLは遅いので、プロセスにつき1回しか実行しない。
    """
    global _SCHEMA_READY
    if _SCHEMA_READY:
        return
    with _get_pool().connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                username      TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at    DATE NOT NULL DEFAULT CURRENT_DATE
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS habits (
                id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                user_id       BIGINT REFERENCES users (id) ON DELETE CASCADE,
                name          TEXT    NOT NULL,
                goal_per_week INTEGER NOT NULL DEFAULT 7,
                category      TEXT    NOT NULL DEFAULT 'その他',
                archived      BOOLEAN NOT NULL DEFAULT FALSE,
                created_at    DATE    NOT NULL DEFAULT CURRENT_DATE,
                UNIQUE (user_id, name)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS checks (
                id       BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                habit_id BIGINT NOT NULL REFERENCES habits (id) ON DELETE CASCADE,
                date     DATE   NOT NULL,
                UNIQUE (habit_id, date)
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_checks_date ON checks (date)")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS journals (
                id      BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                user_id BIGINT REFERENCES users (id) ON DELETE CASCADE,
                date    DATE NOT NULL,
                memo    TEXT NOT NULL DEFAULT '',
                UNIQUE (user_id, date)
            )
            """
        )
    _SCHEMA_READY = True


# ============================================================
# ユーザー（users）
# ============================================================
def create_user(username: str, password_hash: str) -> int | None:
    """ユーザーを新規登録し、新しい user_id を返す。ユーザー名が重複なら None。

    最初に登録されたユーザーには、ログイン機能導入前の
    ローカルデータ（user_id が NULL の行）を自動で引き継がせる。
    """
    try:
        with _get_pool().connection() as conn:
            is_first = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"] == 0
            user_id = conn.execute(
                "INSERT INTO users (username, password_hash) VALUES (%s, %s) RETURNING id",
                (username.strip(), password_hash),
            ).fetchone()["id"]
            if is_first:
                conn.execute("UPDATE habits SET user_id = %s WHERE user_id IS NULL", (user_id,))
                conn.execute("UPDATE journals SET user_id = %s WHERE user_id IS NULL", (user_id,))
    except errors.UniqueViolation:
        return None

    if is_first and SEED_DEMO_DATA and not get_habits(user_id):
        _seed_demo_for_user(user_id)
    return user_id


def get_user(username: str) -> dict | None:
    """ユーザー名からユーザーを1件取得する（ログイン認証用）。無ければ None。"""
    with _get_pool().connection() as conn:
        return conn.execute(
            "SELECT id, username, password_hash FROM users WHERE username = %s",
            (username.strip(),),
        ).fetchone()


def _seed_demo_for_user(user_id: int) -> None:
    """指定ユーザーにデフォルト習慣＋約70日分のデモチェック履歴を投入する。"""
    today = today_jst()
    with _get_pool().connection() as conn:
        for name, (goal, cat) in DEFAULT_HABITS.items():
            habit_id = conn.execute(
                "INSERT INTO habits (user_id, name, goal_per_week, category) "
                "VALUES (%s, %s, %s, %s) RETURNING id",
                (user_id, name, goal, cat),
            ).fetchone()["id"]
            for off in DEMO_CHECK_OFFSETS.get(name, []):
                day = (today - datetime.timedelta(days=off)).isoformat()
                conn.execute(
                    "INSERT INTO checks (habit_id, date) VALUES (%s, %s) "
                    "ON CONFLICT (habit_id, date) DO NOTHING",
                    (habit_id, day),
                )


# ============================================================
# 習慣（habits）— すべて user_id で絞り込む
# ============================================================
def get_habits(user_id: int) -> list[dict]:
    with _get_pool().connection() as conn:
        return conn.execute(
            "SELECT id, name, goal_per_week, category FROM habits "
            "WHERE user_id = %s AND archived = FALSE ORDER BY id",
            (user_id,),
        ).fetchall()


def get_archived_habits(user_id: int) -> list[dict]:
    with _get_pool().connection() as conn:
        return conn.execute(
            "SELECT id, name FROM habits WHERE user_id = %s AND archived = TRUE ORDER BY id",
            (user_id,),
        ).fetchall()


def add_habit(user_id: int, name: str, goal_per_week: int, category: str) -> bool:
    """習慣を1件追加する。同じユーザー内で同名の習慣があれば False。"""
    try:
        with _get_pool().connection() as conn:
            conn.execute(
                "INSERT INTO habits (user_id, name, goal_per_week, category) "
                "VALUES (%s, %s, %s, %s)",
                (user_id, name.strip(), goal_per_week, category),
            )
        return True
    except errors.UniqueViolation:
        return False


def update_habit(
    user_id: int, habit_id: int, name: str, category: str, goal_per_week: int
) -> bool:
    """習慣を上書き保存する。WHERE に user_id も含める（所有権ガード）。"""
    try:
        with _get_pool().connection() as conn:
            cur = conn.execute(
                "UPDATE habits SET name = %s, category = %s, goal_per_week = %s "
                "WHERE id = %s AND user_id = %s",
                (name.strip(), category, goal_per_week, habit_id, user_id),
            )
            return cur.rowcount > 0  # 実際に1行更新できたときだけ True
    except errors.UniqueViolation:
        return False


def archive_habit(user_id: int, habit_id: int) -> None:
    with _get_pool().connection() as conn:
        conn.execute(
            "UPDATE habits SET archived = TRUE WHERE id = %s AND user_id = %s",
            (habit_id, user_id),
        )


def restore_habit(user_id: int, habit_id: int) -> None:
    with _get_pool().connection() as conn:
        conn.execute(
            "UPDATE habits SET archived = FALSE WHERE id = %s AND user_id = %s",
            (habit_id, user_id),
        )


def delete_habit(user_id: int, habit_id: int) -> None:
    """物理削除。ON DELETE CASCADE でチェック記録も連鎖削除される。"""
    with _get_pool().connection() as conn:
        conn.execute(
            "DELETE FROM habits WHERE id = %s AND user_id = %s", (habit_id, user_id)
        )


# ============================================================
# チェック履歴（checks）— habits を JOIN して user_id で絞り込む
# ============================================================
def set_check(user_id: int, habit_id: int, date_iso: str, checked: bool) -> None:
    with _get_pool().connection() as conn:
        owned = conn.execute(
            "SELECT 1 FROM habits WHERE id = %s AND user_id = %s", (habit_id, user_id)
        ).fetchone()
        if owned is None:  # 所有権ガード
            return
        if checked:
            conn.execute(
                "INSERT INTO checks (habit_id, date) VALUES (%s, %s) "
                "ON CONFLICT (habit_id, date) DO NOTHING",
                (habit_id, date_iso),
            )
        else:
            conn.execute(
                "DELETE FROM checks WHERE habit_id = %s AND date = %s",
                (habit_id, date_iso),
            )


def get_checks_between(user_id: int, start_iso: str, end_iso: str) -> list[dict]:
    """期間内のチェックを取得する。

    互換ポイント: PostgreSQLのDATE型は datetime.date で返ってくるが、
    app.py はISO文字列を期待しているので、ここで isoformat() に変換する。
    """
    with _get_pool().connection() as conn:
        rows = conn.execute(
            """
            SELECT c.habit_id, c.date
            FROM checks c
            JOIN habits h ON h.id = c.habit_id
            WHERE h.user_id = %s AND c.date BETWEEN %s AND %s
            """,
            (user_id, start_iso, end_iso),
        ).fetchall()
    return [{"habit_id": r["habit_id"], "date": r["date"].isoformat()} for r in rows]


def get_check_dates_by_habit(user_id: int) -> dict[int, set[datetime.date]]:
    """習慣ごとの「チェック済み日付の集合」を返す（ストリーク計算用）。"""
    with _get_pool().connection() as conn:
        rows = conn.execute(
            """
            SELECT c.habit_id, c.date
            FROM checks c
            JOIN habits h ON h.id = c.habit_id
            WHERE h.user_id = %s
            """,
            (user_id,),
        ).fetchall()

    result: dict[int, set[datetime.date]] = {}
    for row in rows:
        result.setdefault(row["habit_id"], set()).add(row["date"])  # 既にdate型
    return result


def get_daily_counts(user_id: int, start_iso: str, end_iso: str) -> dict[str, int]:
    """日ごとのチェック数 {ISO日付: 回数}（ヒートマップ用）。キーは文字列に変換。"""
    with _get_pool().connection() as conn:
        rows = conn.execute(
            """
            SELECT c.date, COUNT(*) AS cnt
            FROM checks c
            JOIN habits h ON h.id = c.habit_id
            WHERE h.user_id = %s AND c.date BETWEEN %s AND %s
            GROUP BY c.date
            """,
            (user_id, start_iso, end_iso),
        ).fetchall()
    return {row["date"].isoformat(): row["cnt"] for row in rows}


def calc_current_streak(dates: set[datetime.date], today: datetime.date) -> int:
    """「現在の連続達成日数」を数える。今日が未チェックなら昨日から数える（猶予）。"""
    day = today if today in dates else today - datetime.timedelta(days=1)
    streak = 0
    while day in dates:
        streak += 1
        day -= datetime.timedelta(days=1)
    return streak


# ============================================================
# ジャーナル（journals）
# ============================================================
def get_journals_between(user_id: int, start_iso: str, end_iso: str) -> dict[str, str]:
    """{ISO日付: メモ} の辞書。キーはapp.py互換のため文字列に変換して返す。"""
    with _get_pool().connection() as conn:
        rows = conn.execute(
            "SELECT date, memo FROM journals "
            "WHERE user_id = %s AND date BETWEEN %s AND %s",
            (user_id, start_iso, end_iso),
        ).fetchall()
    return {row["date"].isoformat(): row["memo"] for row in rows}


def set_journal(user_id: int, date_iso: str, memo: str) -> None:
    """その日のメモを保存する（空文字なら削除、既存ならUPSERTで上書き）。"""
    memo = memo.strip()
    with _get_pool().connection() as conn:
        if not memo:
            conn.execute(
                "DELETE FROM journals WHERE user_id = %s AND date = %s",
                (user_id, date_iso),
            )
        else:
            conn.execute(
                """
                INSERT INTO journals (user_id, date, memo) VALUES (%s, %s, %s)
                ON CONFLICT (user_id, date) DO UPDATE SET memo = excluded.memo
                """,
                (user_id, date_iso, memo),
            )
