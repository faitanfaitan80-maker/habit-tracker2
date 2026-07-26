"""
auth.py — パスワードの安全なハッシュ化と検証（Python標準ライブラリのみ使用）

【絶対のルール】パスワードは平文（そのままの文字列）でDBに保存しない。
代わりに「ハッシュ値」（元に戻せない変換結果）を保存し、
ログイン時は入力されたパスワードを同じ方法で変換して比較する。

【この実装の3つの防御】
1. ソルト(salt): ユーザーごとにランダムな16バイトを混ぜてからハッシュ化する。
   → 同じパスワードでも毎回違うハッシュになり、
     「よくあるパスワードのハッシュ値一覧表（レインボーテーブル）」との照合を無効化できる。
2. ストレッチング: ハッシュ計算を60万回繰り返して"わざと遅く"する。
   → 利用者のログインは一瞬だが、攻撃者の総当たりは60万倍遅くなる。
3. タイミング攻撃対策: 比較には == ではなく hmac.compare_digest を使う。
   → 「何文字目まで一致したか」が比較にかかる時間から漏れるのを防ぐ。
"""

import hashlib
import hmac
import os

# PBKDF2-HMAC-SHA256 の反復回数（OWASP推奨の60万回）
ITERATIONS = 600_000


def hash_password(password: str) -> str:
    """パスワードをハッシュ化して、DB保存用の文字列を返す。

    保存形式: 'pbkdf2_sha256$反復回数$ソルト(hex)$ハッシュ(hex)'
    アルゴリズム名と反復回数も一緒に保存しておくことで、
    将来もっと強い設定に変えても、古いユーザーの検証ができる。
    """
    salt = os.urandom(16)  # 暗号用途の乱数で16バイトのソルトを生成
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """入力されたパスワードが、保存済みハッシュと一致するか検証する。"""
    try:
        _algo, iterations, salt_hex, hash_hex = stored.split("$")
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iterations),
        )
        return hmac.compare_digest(digest.hex(), hash_hex)
    except (ValueError, AttributeError):
        # 保存形式が壊れている等 → 一致しない扱いにする
        return False
