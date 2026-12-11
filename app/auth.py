"""ReelForge — auth: register / login / session cookie.

Passwords: PBKDF2-HMAC-SHA256, 200k iterations, per-user random salt.
Only the hash + salt are stored, never the password. Sessions are HMAC
signed cookies (SECRET_KEY env). No token or password value is ever
logged.
"""

import base64
import hashlib
import hmac
import os
import secrets
import time

from . import db

COOKIE_NAME = "reelforge_session"
SESSION_TTL_S = 30 * 24 * 3600  # 30 days
_PBKDF2_ITERATIONS = 200_000

DEFAULT_SECRET = "reelforge-dev-secret-change-me"


def secret_key() -> str:
    return os.environ.get("SECRET_KEY") or DEFAULT_SECRET


def secret_is_default() -> bool:
    return not os.environ.get("SECRET_KEY")


def hash_password(password: str, salt_hex: str) -> str:
    salt = bytes.fromhex(salt_hex)
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS
    ).hex()


def new_salt() -> str:
    return secrets.token_hex(16)


def admin_usernames() -> set:
    """Usernames (comma-separated ADMIN_USERNAMES env) that are always
    admins. Lets Hassan register with his own chosen username/password
    and still get unlimited credits, without sharing ADMIN_PASSWORD."""
    raw = os.environ.get("ADMIN_USERNAMES") or ""
    return {u.strip().lower() for u in raw.split(",") if u.strip()}


def create_user(username: str, password: str, role: str = "user"):
    """Returns (user_dict, error). Error is a Roman Urdu string or None."""
    username = (username or "").strip().lower()
    if username in admin_usernames():
        role = "admin"
    if not username or len(username) < 3 or len(username) > 32:
        return None, "Username kam az kam 3 harf ka hona chahiye"
    if not all(c.isalnum() or c in "_-." for c in username):
        return None, "Username mein sirf harf, number, _ - . istemal karein"
    if not password or len(password) < 4:
        return None, "Password kam az kam 4 harf ka hona chahiye"
    salt = new_salt()
    pw_hash = hash_password(password, salt)
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    conn = db.connect()
    try:
        with db._lock:
            cur = conn.execute(
                "SELECT id FROM users WHERE username = ?", (username,))
            if cur.fetchone():
                return None, "Ye username pehle se maujood hai"
            cur = conn.execute(
                "INSERT INTO users (username, password_hash, salt, role,"
                " credits_balance, created_at) VALUES (?, ?, ?, ?, 0, ?)",
                (username, pw_hash, salt, role, now))
            conn.commit()
            user_id = cur.lastrowid
        return get_user_by_id(user_id), None
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_user_by_id(user_id: int):
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT id, username, role, credits_balance, last_daily_grant,"
            " created_at FROM users WHERE id = ?", (user_id,)).fetchone()
        return db.row_to_dict(row)
    finally:
        conn.close()


def get_user_by_username(username: str):
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT * FROM users WHERE username = ?",
            ((username or "").strip().lower(),)).fetchone()
        return db.row_to_dict(row)
    finally:
        conn.close()


def verify_password(username: str, password: str):
    """Returns the public user dict on success, else None."""
    user = get_user_by_username(username)
    if not user:
        return None
    if hmac.compare_digest(
            hash_password(password, user["salt"]), user["password_hash"]):
        if user["username"] in admin_usernames() \
                and user["role"] != "admin":
            conn = db.connect()
            try:
                with db._lock:
                    conn.execute(
                        "UPDATE users SET role = 'admin' WHERE id = ?",
                        (user["id"],))
                    conn.commit()
            finally:
                conn.close()
            user["role"] = "admin"
        return {k: v for k, v in user.items()
                if k not in ("password_hash", "salt")}
    return None


def make_session_cookie(user_id: int) -> str:
    expiry = int(time.time()) + SESSION_TTL_S
    payload = f"{user_id}.{expiry}".encode("utf-8")
    sig = hmac.new(secret_key().encode("utf-8"), payload,
                   hashlib.sha256).hexdigest()
    raw = f"{user_id}.{expiry}.{sig}".encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def verify_session_cookie(value: str):
    """Returns user_id or None."""
    if not value:
        return None
    try:
        raw = base64.urlsafe_b64decode(value.encode("ascii")).decode("utf-8")
        user_id_s, expiry_s, sig = raw.split(".")
        payload = f"{user_id_s}.{expiry_s}".encode("utf-8")
        expected = hmac.new(secret_key().encode("utf-8"), payload,
                            hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        if int(expiry_s) < int(time.time()):
            return None
        return int(user_id_s)
    except Exception:
        return None


def seed_admins() -> None:
    """Ensure hassan + muse exist as admins on every startup.

    If ADMIN_PASSWORD is set, it is the source of truth: both admin
    accounts are created if missing and their passwords are (re)set to
    it — so setting the Railway variable later (or changing it) takes
    effect on the next restart instead of locking the admins out.
    If ADMIN_PASSWORD is unset and no users exist yet, seed with a
    random password printed ONCE in the startup log. If users already
    exist and ADMIN_PASSWORD is unset, do nothing.
    """
    conn = db.connect()
    try:
        admin_pw = os.environ.get("ADMIN_PASSWORD")
        if admin_pw:
            now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            for username in ("hassan", "muse"):
                salt = new_salt()
                pw_hash = hash_password(admin_pw, salt)
                row = conn.execute(
                    "SELECT id FROM users WHERE username = ?",
                    (username,)).fetchone()
                if row:
                    conn.execute(
                        "UPDATE users SET password_hash = ?, salt = ?,"
                        " role = 'admin' WHERE username = ?",
                        (pw_hash, salt, username))
                else:
                    conn.execute(
                        "INSERT INTO users (username, password_hash, salt,"
                        " role, credits_balance, created_at)"
                        " VALUES (?, ?, ?, 'admin', 0, ?)",
                        (username, pw_hash, salt, now))
            conn.commit()
            print("[reelforge] Admin users ensured from ADMIN_PASSWORD:"
                  " hassan, muse (role=admin).", flush=True)
            return
        count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if count > 0:
            return
        admin_pw = secrets.token_urlsafe(16)
        print("[reelforge] WARNING: ADMIN_PASSWORD set nahi hai — "
              "admin users ke liye random password banaya gaya hai.",
              flush=True)
        print("[reelforge] ADMIN PASSWORD (sirf ek dafa dikhaya ja "
              "raha hai, isay save kar lein): "
              f"{admin_pw}", flush=True)
        print("[reelforge] Railway par ADMIN_PASSWORD variable set "
              "karein aur server restart karein.", flush=True)
        for username in ("hassan", "muse"):
            salt = new_salt()
            pw_hash = hash_password(admin_pw, salt)
            now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            conn.execute(
                "INSERT INTO users (username, password_hash, salt, role,"
                " credits_balance, created_at) VALUES (?, ?, ?, 'admin',"
                " 0, ?)",
                (username, pw_hash, salt, now))
        conn.commit()
        print("[reelforge] Admin users seeded: hassan, muse (role=admin).",
              flush=True)
    finally:
        conn.close()
