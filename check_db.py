"""
check_db.py — Supabase (PostgreSQL) 接続チェック用ミニアプリ

使い方:
    1. .streamlit/secrets.toml に [postgres] url を設定する
    2. streamlit run check_db.py
    3. 「接続成功」と4テーブルの存在確認が出ればOK

このファイルの _connect() が、次のステップで db.py に移植する
「PostgreSQL版の接続関数」の原型になる。
"""

import psycopg
from psycopg.rows import dict_row
import streamlit as st

st.set_page_config(page_title="DB接続チェック", page_icon="🔌")
st.title("🔌 Supabase 接続チェック")


def _connect() -> psycopg.Connection:
    """secrets.toml の接続文字列でPostgreSQLへ接続する。

    row_factory=dict_row を指定すると、結果を row["列名"] の形で
    取り出せる（SQLite版の row_factory = sqlite3.Row と同じ役割）。
    """
    return psycopg.connect(
        st.secrets["postgres"]["url"],
        row_factory=dict_row,
        connect_timeout=10,
    )


try:
    with _connect() as conn:  # withブロックを抜けると自動でcommit＆close
        version = conn.execute("SELECT version()").fetchone()["version"]
        rows = conn.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public'
            ORDER BY table_name
            """
        ).fetchall()

    st.success("接続成功！")
    st.write("サーバー:", version.split(" on ")[0])

    found = {r["table_name"] for r in rows}
    expected = {"users", "habits", "checks", "journals"}
    st.write("publicスキーマのテーブル:", sorted(found) or "（なし）")

    if expected <= found:
        st.success("必要な4テーブル（users / habits / checks / journals）がすべて存在します ✓")
        st.caption("次のステップ: db.py をPostgreSQL版に差し替えれば移行完了です")
    else:
        st.warning(
            f"不足しているテーブル: {sorted(expected - found)}\n\n"
            "SupabaseのSQL Editorで supabase_schema.sql を実行してください"
        )

except KeyError:
    st.error("`.streamlit/secrets.toml` に [postgres] セクションの url が見つかりません")
    st.code('[postgres]\nurl = "postgresql://postgres.xxxx:パスワード@aws-0-....pooler.supabase.com:5432/postgres"', language="toml")
except Exception as e:
    st.error(f"接続失敗: {e}")
    st.info(
        "チェックポイント:\n"
        "- ホスト名が **Session pooler**（`...pooler.supabase.com`）になっているか\n"
        "- パスワード部分を実際のDBパスワードに置き換えたか\n"
        "- パスワードに記号が含まれる場合、URLエンコードが必要（例: `@` → `%40`）"
    )
