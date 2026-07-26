-- ============================================================
-- Habit Tracker — Supabase (PostgreSQL) テーブル作成スクリプト
--
-- 使い方: Supabaseダッシュボード → SQL Editor → New query に
--         このファイルの中身を貼り付けて「Run」を1回実行する
-- （IF NOT EXISTS 付きなので、誤って2回実行しても安全）
--
-- SQLite版との主な違い:
--   AUTOINCREMENT      → GENERATED ALWAYS AS IDENTITY（現在の推奨。SERIALは旧式）
--   archived 0/1       → BOOLEAN型（TRUE/FALSE）
--   date TEXT          → DATE型（本物の日付型。比較・集計がより安全に）
--   PRAGMA foreign_keys→ 不要（PostgreSQLは外部キーを常に強制する）
-- ============================================================

-- ① ユーザー
CREATE TABLE IF NOT EXISTS users (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at    DATE NOT NULL DEFAULT CURRENT_DATE
);

-- ② 習慣（ユーザーごと）
CREATE TABLE IF NOT EXISTS habits (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id       BIGINT REFERENCES users (id) ON DELETE CASCADE,
    name          TEXT    NOT NULL,
    goal_per_week INTEGER NOT NULL DEFAULT 7,
    category      TEXT    NOT NULL DEFAULT 'その他',
    archived      BOOLEAN NOT NULL DEFAULT FALSE,
    created_at    DATE    NOT NULL DEFAULT CURRENT_DATE,
    UNIQUE (user_id, name)                 -- 同じユーザー内でのみ習慣名の重複を禁止
);

-- ③ チェック履歴（1チェック=1行）
CREATE TABLE IF NOT EXISTS checks (
    id       BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    habit_id BIGINT NOT NULL REFERENCES habits (id) ON DELETE CASCADE,
    date     DATE   NOT NULL,
    UNIQUE (habit_id, date)                -- 同じ習慣を同じ日に二重チェックできない
);
CREATE INDEX IF NOT EXISTS idx_checks_date ON checks (date);

-- ④ デイリージャーナル（ユーザーごと・1日1メモ）
CREATE TABLE IF NOT EXISTS journals (
    id      BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id BIGINT REFERENCES users (id) ON DELETE CASCADE,
    date    DATE NOT NULL,
    memo    TEXT NOT NULL DEFAULT '',
    UNIQUE (user_id, date)
);

-- ============================================================
-- セキュリティ強化: RLS（行レベルセキュリティ）を有効化する
--
-- SupabaseにはREST API（PostgREST）経由の入口もあるが、
-- このアプリはStreamlitサーバーからのDB直結しか使わない。
-- RLSを有効化しつつポリシーを1つも作らないことで、
-- REST API経由の読み書きを完全にブロックできる。
-- ※ アプリの接続（テーブル所有者=postgres）はRLSの影響を受けないので動作はそのまま
-- ============================================================
ALTER TABLE users    ENABLE ROW LEVEL SECURITY;
ALTER TABLE habits   ENABLE ROW LEVEL SECURITY;
ALTER TABLE checks   ENABLE ROW LEVEL SECURITY;
ALTER TABLE journals ENABLE ROW LEVEL SECURITY;
