"""
migrate_data.py — habits.db(SQLite) → Supabase(PostgreSQL) データ引っ越しスクリプト

【使い方（1回だけ実行する）】
    1. .streamlit/secrets.toml に移行先の [postgres] url が設定されていること
    2. 同じフォルダに habits.db（移行元）があること
    3. python migrate_data.py を実行

【安全設計】
- 移行先が空でなければ中止する（うっかり二重実行してデータが混ざるのを防ぐ）
- 全INSERTを1つのトランザクションで行う
  → 途中で失敗したら「全部なかったこと」になり、中途半端な状態にならない
- users → habits → checks / journals の順で挿入する
  （子テーブルが親のidを参照しているため、親から先に入れないと外部キー違反になる）
- SQLite側の id をそのまま維持する
  → checks.habit_id などの「つながり」が一切壊れない
"""

import sqlite3
import sys
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
import streamlit as st

SQLITE_PATH = Path(__file__).parent / "habits.db"

# ------------------------------------------------------------
# 0. 事前チェック
# ------------------------------------------------------------
if not SQLITE_PATH.exists():
    sys.exit(f"中止: 移行元 {SQLITE_PATH} が見つかりません")

try:
    PG_URL = st.secrets["postgres"]["url"]
except (KeyError, FileNotFoundError):
    sys.exit("中止: .streamlit/secrets.toml に [postgres] url が設定されていません")

# ------------------------------------------------------------
# 1. SQLiteから全データを読み込む
# ------------------------------------------------------------
src = sqlite3.connect(SQLITE_PATH)
src.row_factory = sqlite3.Row

users    = src.execute("SELECT id, username, password_hash FROM users ORDER BY id").fetchall()
habits   = src.execute(
    "SELECT id, user_id, name, goal_per_week, category, archived FROM habits ORDER BY id"
).fetchall()
checks   = src.execute("SELECT id, habit_id, date FROM checks ORDER BY id").fetchall()
journals = src.execute("SELECT id, user_id, date, memo FROM journals ORDER BY id").fetchall()
src.close()

print(f"移行元(SQLite): users={len(users)} habits={len(habits)} "
      f"checks={len(checks)} journals={len(journals)}")

# ------------------------------------------------------------
# 2. PostgreSQLへ書き込む（1トランザクション）
# ------------------------------------------------------------
with psycopg.connect(PG_URL, row_factory=dict_row) as conn:

    # --- 二重実行ガード: 移行先の4テーブルがすべて空であること ---
    for table in ("users", "habits", "checks", "journals"):
        count = conn.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()["c"]
        if count > 0:
            sys.exit(
                f"中止: 移行先の {table} にすでに {count} 行あります。\n"
                "やり直す場合は SupabaseのSQL Editor で次を実行してから再度どうぞ:\n"
                "  TRUNCATE users, habits, checks, journals RESTART IDENTITY CASCADE;"
            )

    # --- 親から順に、idを維持したままINSERT ---
    # id列は GENERATED ALWAYS（通常は手動指定禁止）なので、
    # 引っ越しのときだけ OVERRIDING SYSTEM VALUE で明示的に上書きする
    for u in users:
        conn.execute(
            "INSERT INTO users (id, username, password_hash) "
            "OVERRIDING SYSTEM VALUE VALUES (%s, %s, %s)",
            (u["id"], u["username"], u["password_hash"]),
        )
    for h in habits:
        conn.execute(
            "INSERT INTO habits (id, user_id, name, goal_per_week, category, archived) "
            "OVERRIDING SYSTEM VALUE VALUES (%s, %s, %s, %s, %s, %s)",
            (h["id"], h["user_id"], h["name"], h["goal_per_week"],
             h["category"], bool(h["archived"])),   # 0/1 → BOOLEAN
        )
    for c in checks:
        conn.execute(
            "INSERT INTO checks (id, habit_id, date) "
            "OVERRIDING SYSTEM VALUE VALUES (%s, %s, %s)",
            (c["id"], c["habit_id"], c["date"]),    # 'YYYY-MM-DD'文字列はDATEに自動変換
        )
    for j in journals:
        conn.execute(
            "INSERT INTO journals (id, user_id, date, memo) "
            "OVERRIDING SYSTEM VALUE VALUES (%s, %s, %s, %s)",
            (j["id"], j["user_id"], j["date"], j["memo"]),
        )

    # --- 採番カウンタ(シーケンス)を最大idの続きに合わせる ---
    # これを忘れると、次にアプリで新規登録した瞬間に
    # 「id=1はもうある」という重複エラーで落ちる（超重要！）
    for table in ("users", "habits", "checks", "journals"):
        conn.execute(
            f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
            f"(SELECT COALESCE(MAX(id), 1) FROM {table}))"
        )

    # --- 検証: 行数が一致しているか ---
    print("移行先(PostgreSQL):", end=" ")
    expected = {"users": len(users), "habits": len(habits),
                "checks": len(checks), "journals": len(journals)}
    for table, want in expected.items():
        got = conn.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()["c"]
        mark = "✓" if got == want else "✗ 不一致!"
        print(f"{table}={got}{mark}", end=" ")
        if got != want:
            sys.exit("\n中止: 行数が一致しません（トランザクションにより全て取り消されます）")
    print()

# withブロックを正常に抜けた時点で commit（＝ここで初めてデータが確定する）
print("移行完了！ streamlit run app.py でSupabase版アプリを起動して確認してください。")
