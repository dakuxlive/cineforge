"""ReelForge — credits ledger.

Rules (Hassan's brief + Flow's observed behaviour):
- Regular users: 50 free credits/day. Grant is lazy and tops the balance
  UP TO 50 (never above 50 from daily grants). Unused daily credits do
  NOT roll over.
- Admins: unlimited. Balance checks are skipped; generations are still
  recorded in the ledger with delta=0, reason='generation'.
- Costs: 8s clip = 10 credits, 4s clip = 5 credits; each extra output
  multiplies the cost.
- FAILED generations are NEVER charged. The job runner charges only
  after a real video file exists on disk and verify_clip passes.
- Every balance change goes through apply_delta() inside ONE SQLite
  transaction (ledger row + balance update together). Never update the
  balance without a ledger row.
"""

import json
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import db

PKT = ZoneInfo("Asia/Karachi")
DAILY_ALLOWANCE = 50
COST_PER_CLIP = {4: 5, 8: 10}

REASON_DAILY = "daily_grant"
REASON_GENERATION = "generation"
REASON_ADMIN_GRANT = "admin_grant"
REASON_PURCHASE = "purchase"
REASON_REFUND = "refund"


def now_iso() -> str:
    return datetime.now(PKT).isoformat(timespec="seconds")


def today_pkt() -> str:
    return datetime.now(PKT).strftime("%Y-%m-%d")


def next_refresh_iso() -> str:
    """Next midnight Asia/Karachi, ISO."""
    now = datetime.now(PKT)
    nxt = (now + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0)
    return nxt.isoformat(timespec="seconds")


def cost_for(seconds: int, outputs: int) -> int:
    if seconds not in COST_PER_CLIP:
        raise ValueError("seconds must be 4 or 8")
    if not 1 <= outputs <= 4:
        raise ValueError("outputs must be 1..4")
    return COST_PER_CLIP[seconds] * outputs


def apply_delta(user_id: int, delta: int, reason: str, ref_id=None,
                note: str = None) -> int:
    """Apply ONE balance change atomically: ledger row + balance update
    in a single transaction. Returns the new balance."""
    now = now_iso()
    conn = db.connect()
    try:
        with db._lock:
            with conn:  # single transaction: both statements or neither
                row = conn.execute(
                    "SELECT credits_balance FROM users WHERE id = ?",
                    (user_id,)).fetchone()
                if row is None:
                    raise ValueError(f"user {user_id} not found")
                new_balance = row["credits_balance"] + delta
                conn.execute(
                    "INSERT INTO ledger (user_id, delta, balance_after,"
                    " reason, ref_id, note, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (user_id, delta, new_balance, reason, ref_id, note,
                     now))
                conn.execute(
                    "UPDATE users SET credits_balance = ? WHERE id = ?",
                    (new_balance, user_id))
        return new_balance
    finally:
        conn.close()


def maybe_daily_grant(user_id: int, role: str = "user") -> int:
    """Lazy daily top-up. If the user's last grant date is not today
    (Asia/Karachi), top the balance up TO 50 and stamp the date. Admins
    never need it. Returns the current balance."""
    if role == "admin":
        return get_balance(user_id)
    today = today_pkt()
    conn = db.connect()
    try:
        with db._lock:
            with conn:
                row = conn.execute(
                    "SELECT credits_balance, last_daily_grant FROM users"
                    " WHERE id = ?", (user_id,)).fetchone()
                if row is None:
                    raise ValueError(f"user {user_id} not found")
                balance = row["credits_balance"]
                if row["last_daily_grant"] == today:
                    return balance
                # Stamp the date even when no top-up is needed, so the
                # grant is evaluated exactly once per day.
                conn.execute(
                    "UPDATE users SET last_daily_grant = ? WHERE id = ?",
                    (today, user_id))
                if balance < DAILY_ALLOWANCE:
                    delta = DAILY_ALLOWANCE - balance
                    new_balance = DAILY_ALLOWANCE
                    conn.execute(
                        "INSERT INTO ledger (user_id, delta, balance_after,"
                        " reason, ref_id, created_at)"
                        " VALUES (?, ?, ?, 'daily_grant', NULL, ?)",
                        (user_id, delta, new_balance, now_iso()))
                    conn.execute(
                        "UPDATE users SET credits_balance = ? WHERE id = ?",
                        (new_balance, user_id))
                    return new_balance
                return balance
    finally:
        conn.close()


def get_balance(user_id: int) -> int:
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT credits_balance FROM users WHERE id = ?",
            (user_id,)).fetchone()
        return row["credits_balance"] if row else 0
    finally:
        conn.close()


def get_credits_summary(user_id: int, role: str = "user") -> dict:
    """Shape for GET /api/credits."""
    balance = maybe_daily_grant(user_id, role)
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT id, delta, balance_after, reason, ref_id, note,"
            " created_at FROM ledger WHERE user_id = ?"
            " ORDER BY id DESC LIMIT 50",
            (user_id,)).fetchall()
        history = [db.row_to_dict(r) for r in rows]
    finally:
        conn.close()
    if role == "admin":
        return {
            "balance": None,
            "daily_allowance": DAILY_ALLOWANCE,
            "unlimited": True,
            "refresh_at": next_refresh_iso(),
            "history": history,
        }
    return {
        "balance": balance,
        "daily_allowance": DAILY_ALLOWANCE,
        "unlimited": False,
        "refresh_at": next_refresh_iso(),
        "history": history,
    }


def has_enough(user_id: int, role: str, cost: int) -> bool:
    if role == "admin":
        return True
    return maybe_daily_grant(user_id, role) >= cost


def record_generation(user_id: int, role: str, cost: int, job_id: str,
                      note: str = None) -> None:
    """Record a successful generation. Admins: delta=0 ledger row.
    Regular users: delta=-cost. Call ONLY after the video is verified."""
    if role == "admin":
        apply_delta(user_id, 0, REASON_GENERATION, ref_id=job_id,
                    note=note or "admin unlimited")
    else:
        apply_delta(user_id, -cost, REASON_GENERATION, ref_id=job_id,
                    note=note)


def refund(user_id: int, amount: int, job_id: str,
           note: str = "generation refund") -> int:
    return apply_delta(user_id, amount, REASON_REFUND, ref_id=job_id,
                       note=note)
