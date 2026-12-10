# Requires: pip install pyTelegramBotAPI requests weasyprint fpdf2
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
import base64
import html
import io
import json
import mimetypes
import os
import random
import re
import signal
import sqlite3
import string
import threading
import time
import uuid

import requests
import telebot
from telebot import types

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STARTED_AT = time.time()


def _load_dotenv(path: str) -> None:
    if not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k and k not in os.environ:
                    os.environ[k] = v
    except OSError:
        pass


_load_dotenv(os.path.join(BASE_DIR, ".env"))

# ================= CONFIG (PRIVATE GITHUB READY) =================
HUB_BRAND = (os.getenv("HUB_BRAND") or "mdayub Super Bot").strip()

# BotFather token: GitHub Secret (SUPER_BOT_TOKEN / BOT_TOKEN) ya fallback token
BOT_TOKEN = (
    os.getenv("SUPER_BOT_TOKEN")
    or os.getenv("BOT_TOKEN")
    or "8925673767:AAGcJmNLNY2mOydPpw7c9x2wB-x0ukCo9F8"
).strip()
if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN set nahi hai!")

# Default Admin Telegram ID
DEFAULT_ADMIN_IDS: set[int] = {8470288692}
ENV_ADMIN_IDS: set[int] = set(DEFAULT_ADMIN_IDS)
for _raw_id in (os.getenv("ADMIN_IDS") or "").split(","):
    _raw_id = _raw_id.strip()
    if _raw_id.lstrip("-").isdigit():
        ENV_ADMIN_IDS.add(int(_raw_id))

# Groq API Key (GitHub Secret GROQ_API_KEY, ya yahan paste karein, ya /setgroq bhejein)
DEFAULT_GROQ_API_KEY = ""
OCR_SPACE_API_KEY = (os.getenv("OCR_SPACE_API_KEY") or "helloworld").strip()

try:
    RUN_MINUTES = int((os.getenv("RUN_MINUTES") or "0").strip())
except ValueError:
    RUN_MINUTES = 0

NOTIFY_ADMIN_ON_START = (os.getenv("NOTIFY_ADMIN_ON_START") or "1").strip() == "1"

# Astra (OpenAI Android Backend) Config
BASE_OAI      = "https://android.chat.openai.com"
COUNTRY       = "IN"
TZ            = "Asia/Kolkata"
TZ_OFF        = -360
IST           = timezone(timedelta(hours=5, minutes=30))
PARTS_PATH    = "/message/content/parts/0"
DEFAULT_MODEL = (os.getenv("GPT_MODEL") or "auto").strip() or "auto"
AUTH_OAI      = (os.getenv("CHATGPT_TOKEN") or os.getenv("OPENAI_AUTH") or "").strip()

# TempMail Free Providers (Zero API Key)
MAIL_APIS = ["https://api.mail.tm", "https://api.mail.gw"]

DB_PATH     = os.path.join(BASE_DIR, "super_bot.db")
DEVICE_FILE = os.path.join(BASE_DIR, "device.id")
RAW_LOG     = os.path.join(BASE_DIR, "sse_last.log")
BUILD       = "mdayub-superhub v1.0"

DEFAULT_SETTINGS = {
    "bot_enabled": "1",               # Master ON/OFF
    "mod_astra": "1",                 # Astra (GPT-6) module ON/OFF
    "mod_mdayub": "1",                # mdayub AI (White-Label Groq) ON/OFF
    "mod_tempmail": "1",              # TempMail + OTP module ON/OFF
    "bot_name": "mdayub AI",          # White-label AI name
    "owner_name": "md ayub",          # White-label Owner name
    "model_label": "mdayub-v1",       # White-label Model badge
    "persona_style": "friendly",      # friendly | pro | savage
    "custom_persona": "",
    "daily_limit": "40",              # 0 = unlimited
    "cooldown_sec": "3",
    "max_prompt_chars": "3500",
    "private_mode": "0",              # 1 = sirf VIP (3-5 friends) + Admin
    "allow_groups": "1",
    "allow_model_switch": "1",
    "global_code_files": "1",
    "allow_images": "1",
    "groq_api_key": DEFAULT_GROQ_API_KEY,
    "force_sub_enabled": "0",
    "force_sub_channel": "",
}

# Modes
MODE_ASTRA    = "astra"
MODE_MDAYUB   = "mdayub"
MODE_TEMPMAIL = "tempmail"

MODE_LABELS = {
    MODE_ASTRA:    "⚡ Astra (GPT-6)",
    MODE_MDAYUB:   "🧠 mdayub AI",
    MODE_TEMPMAIL: "📧 TempMail",
}

# Bottom Keyboard Buttons
BTN_SWITCH     = "🔄 Switch Bot"
BTN_NEW_CHAT   = "🆕 New Chat"
BTN_MAKE_PDF   = "📄 Make PDF"
BTN_MODEL      = "🤖 Model"
BTN_SPEED      = "⚡ Fast / Smart"
BTN_CODE_FILES = "📁 Code Files"
BTN_ABOUT      = "ℹ️ Bot Info"
BTN_USAGE      = "📊 My Usage"
BTN_NEW_MAIL   = "📧 New Email"
BTN_INBOX      = "📥 Check Inbox"
BTN_MY_MAIL    = "📋 My Email"
BTN_DEL_MAIL   = "🗑️ Delete Mail"
BTN_ADMIN      = "👑 Admin Panel"
BTN_POWER      = "⚡ Bot ON/OFF"

PENDING_PDF_CHATS: set[int] = set()
CANCEL_WORDS = {"cancel", "stop", "off", "exit", "back", "nahi", "no", "band", "mat"}
LAST_REPLIES_CACHE: dict[tuple[int, int], tuple[str, str]] = {}
MAX_REPLY_CACHE = 80

WATCHERS: dict[int, threading.Event] = {}
WATCHERS_LOCK = threading.Lock()
_DEVICE_LOCK = threading.Lock()


def today_ist() -> str:
    return datetime.now(IST).strftime("%Y-%m-%d")


def now_ist_str() -> str:
    return datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S")


def format_uptime() -> str:
    sec = int(time.time() - STARTED_AT)
    d, rem = divmod(sec, 86400)
    h, rem = divmod(rem, 3600)
    m, s = divmod(rem, 60)
    if d:
        return f"{d}d {h}h {m}m"
    if h:
        return f"{h}h {m}m {s}s"
    return f"{m}m {s}s"


def uuid4() -> str:
    return str(uuid.uuid4())


def new_dev() -> str:
    return f"{random.randint(1, 9)}{''.join(str(random.randint(0, 9)) for _ in range(19))}"


def load_device() -> str:
    d = (os.getenv("DEVICE_ID") or "").strip()
    if d:
        return d
    try:
        with open(DEVICE_FILE, encoding="utf-8") as f:
            d = f.read().strip()
        if d:
            return d
    except FileNotFoundError:
        pass
    d = new_dev()
    try:
        with open(DEVICE_FILE, "w", encoding="utf-8") as f:
            f.write(d + "\n")
    except OSError:
        pass
    return d


DEVICE = load_device()


def get_device() -> str:
    with _DEVICE_LOCK:
        return DEVICE


def rotate_device() -> str:
    global DEVICE
    with _DEVICE_LOCK:
        DEVICE = new_dev()
        try:
            with open(DEVICE_FILE, "w", encoding="utf-8") as f:
                f.write(DEVICE + "\n")
        except OSError:
            pass
        return DEVICE


# ================= UNIFIED SQLITE STORE =================
class Store:
    def __init__(self, path: str):
        self.lock = threading.Lock()
        self.cooldowns: dict[int, float] = {}
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self._init_db()

    def _init_db(self) -> None:
        with self.lock:
            self.db.execute("CREATE TABLE IF NOT EXISTS admins(user_id INTEGER PRIMARY KEY, added_at TEXT)")
            self.db.execute("CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT)")
            self.db.execute("CREATE TABLE IF NOT EXISTS oai_sessions(sid TEXT PRIMARY KEY, cid TEXT, pid TEXT)")
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS history("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, sid TEXT, mode TEXT, role TEXT, content TEXT, ts TEXT)"
            )
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS chat_prefs("
                "sid TEXT PRIMARY KEY, active_mode TEXT DEFAULT 'astra', oai_model TEXT DEFAULT 'auto', "
                "last_oai_model TEXT DEFAULT 'unknown', groq_speed TEXT DEFAULT 'smart', code_files INTEGER DEFAULT 1)"
            )
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS mailboxes("
                "user_id INTEGER PRIMARY KEY, api_base TEXT, address TEXT, password TEXT, "
                "token TEXT, acc_id TEXT, created_at TEXT, seen_ids TEXT DEFAULT '[]')"
            )
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS users("
                "user_id INTEGER PRIMARY KEY, username TEXT DEFAULT '', first_name TEXT DEFAULT '', "
                "joined_at TEXT, last_seen TEXT, total_msgs INTEGER DEFAULT 0, daily_msgs INTEGER DEFAULT 0, "
                "daily_date TEXT DEFAULT '', total_mails INTEGER DEFAULT 0, is_banned INTEGER DEFAULT 0, "
                "ban_reason TEXT DEFAULT '', is_vip INTEGER DEFAULT 0, custom_limit INTEGER DEFAULT NULL)"
            )
            for k, v in DEFAULT_SETTINGS.items():
                self.db.execute("INSERT OR IGNORE INTO settings(k, v) VALUES(?, ?)", (k, v))
            for aid in ENV_ADMIN_IDS:
                self.db.execute("INSERT OR IGNORE INTO admins(user_id, added_at) VALUES(?, ?)", (aid, now_ist_str()))
            self.db.commit()

    # ---- Admins & Settings ----
    def get_admins(self) -> set[int]:
        with self.lock:
            rows = self.db.execute("SELECT user_id FROM admins").fetchall()
        return ENV_ADMIN_IDS | {int(r["user_id"]) for r in rows}

    def is_admin(self, uid: int) -> bool:
        return int(uid) in self.get_admins()

    def add_admin(self, uid: int) -> None:
        with self.lock:
            self.db.execute("INSERT OR IGNORE INTO admins(user_id, added_at) VALUES(?, ?)", (int(uid), now_ist_str()))
            self.db.commit()

    def remove_admin(self, uid: int) -> None:
        with self.lock:
            self.db.execute("DELETE FROM admins WHERE user_id=?", (int(uid),))
            self.db.commit()

    def get_setting(self, k: str) -> str:
        with self.lock:
            r = self.db.execute("SELECT v FROM settings WHERE k=?", (k,)).fetchone()
        return r["v"] if r else DEFAULT_SETTINGS.get(k, "")

    def get_int(self, k: str) -> int:
        try:
            return int(self.get_setting(k))
        except (TypeError, ValueError):
            return int(DEFAULT_SETTINGS.get(k, "0"))

    def get_bool(self, k: str) -> bool:
        return self.get_setting(k) == "1"

    def set_setting(self, k: str, v: str) -> None:
        with self.lock:
            self.db.execute("INSERT INTO settings(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))
            self.db.commit()

    def toggle_setting(self, k: str) -> bool:
        nv = not self.get_bool(k)
        self.set_setting(k, "1" if nv else "0")
        return nv

    # ---- Chat Mode & Preferences ----
    def _ensure_prefs(self, sid: str) -> None:
        self.db.execute("INSERT OR IGNORE INTO chat_prefs(sid) VALUES(?)", (sid,))

    def get_mode(self, sid: str) -> str:
        with self.lock:
            r = self.db.execute("SELECT active_mode FROM chat_prefs WHERE sid=?", (sid,)).fetchone()
        m = (r["active_mode"] if r else MODE_ASTRA) or MODE_ASTRA
        return m if m in (MODE_ASTRA, MODE_MDAYUB, MODE_TEMPMAIL) else MODE_ASTRA

    def set_mode(self, sid: str, mode: str) -> None:
        with self.lock:
            self._ensure_prefs(sid)
            self.db.execute("UPDATE chat_prefs SET active_mode=? WHERE sid=?", (mode, sid))
            self.db.commit()

    def get_oai_model(self, sid: str) -> str:
        with self.lock:
            r = self.db.execute("SELECT oai_model FROM chat_prefs WHERE sid=?", (sid,)).fetchone()
        val = (r["oai_model"] if r and r["oai_model"] else DEFAULT_MODEL).strip()
        return DEFAULT_MODEL if val.lower() == "model" else val

    def set_oai_model(self, sid: str, model: str) -> None:
        with self.lock:
            self._ensure_prefs(sid)
            self.db.execute("UPDATE chat_prefs SET oai_model=? WHERE sid=?", (model, sid))
            self.db.commit()

    def get_last_oai_model(self, sid: str) -> str:
        with self.lock:
            r = self.db.execute("SELECT last_oai_model FROM chat_prefs WHERE sid=?", (sid,)).fetchone()
        return (r["last_oai_model"] if r and r["last_oai_model"] else "unknown")

    def set_last_oai_model(self, sid: str, m: str) -> None:
        with self.lock:
            self._ensure_prefs(sid)
            self.db.execute("UPDATE chat_prefs SET last_oai_model=? WHERE sid=?", (m, sid))
            self.db.commit()

    def get_groq_speed(self, sid: str) -> str:
        with self.lock:
            r = self.db.execute("SELECT groq_speed FROM chat_prefs WHERE sid=?", (sid,)).fetchone()
        return (r["groq_speed"] if r and r["groq_speed"] in ("smart", "fast") else "smart")

    def set_groq_speed(self, sid: str, speed: str) -> None:
        with self.lock:
            self._ensure_prefs(sid)
            self.db.execute("UPDATE chat_prefs SET groq_speed=? WHERE sid=?", (speed, sid))
            self.db.commit()

    def get_code_files(self, sid: str) -> bool:
        with self.lock:
            r = self.db.execute("SELECT code_files FROM chat_prefs WHERE sid=?", (sid,)).fetchone()
        return True if (r is None or r["code_files"] is None) else bool(r["code_files"])

    def set_code_files(self, sid: str, enabled: bool) -> None:
        with self.lock:
            self._ensure_prefs(sid)
            self.db.execute("UPDATE chat_prefs SET code_files=? WHERE sid=?", (1 if enabled else 0, sid))
            self.db.commit()

    # ---- OpenAI Session & Separate Mode History ----
    def get_oai_session(self, sid: str):
        with self.lock:
            r = self.db.execute("SELECT cid, pid FROM oai_sessions WHERE sid=?", (sid,)).fetchone()
        return (r["cid"], r["pid"]) if r else (None, None)

    def save_oai_session(self, sid: str, cid: str, pid: str) -> None:
        with self.lock:
            self.db.execute(
                "INSERT INTO oai_sessions(sid, cid, pid) VALUES(?, ?, ?) "
                "ON CONFLICT(sid) DO UPDATE SET cid=excluded.cid, pid=excluded.pid",
                (sid, cid, pid),
            )
            self.db.commit()

    def clear_mode_history(self, sid: str, mode: str) -> None:
        with self.lock:
            if mode == MODE_ASTRA:
                self.db.execute("DELETE FROM oai_sessions WHERE sid=?", (sid,))
            self.db.execute("DELETE FROM history WHERE sid=? AND mode=?", (sid, mode))
            self.db.commit()

    def add_history(self, sid: str, mode: str, role: str, content: str) -> None:
        trimmed = (content or "").strip()[:2200]
        if not trimmed:
            return
        with self.lock:
            self.db.execute(
                "INSERT INTO history(sid, mode, role, content, ts) VALUES(?, ?, ?, ?, ?)",
                (sid, mode, role, trimmed, now_ist_str()),
            )
            self.db.execute(
                "DELETE FROM history WHERE sid=? AND mode=? AND id NOT IN "
                "(SELECT id FROM history WHERE sid=? AND mode=? ORDER BY id DESC LIMIT 12)",
                (sid, mode, sid, mode),
            )
            self.db.commit()

    def get_history_messages(self, sid: str, mode: str, limit: int = 10) -> list[dict]:
        with self.lock:
            rows = self.db.execute(
                "SELECT role, content FROM history WHERE sid=? AND mode=? ORDER BY id DESC LIMIT ?",
                (sid, mode, limit),
            ).fetchall()
        return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]

    def get_history_text(self, sid: str, mode: str, limit: int = 8) -> str:
        msgs = self.get_history_messages(sid, mode, limit)
        if not msgs:
            return ""
        lines = ["[Pichli conversation ka context:]"]
        for m in msgs:
            lines.append(f"{'User' if m['role'] == 'user' else 'Assistant'}: {m['content'][:550]}")
        return "\n".join(lines)

    # ---- TempMail Mailboxes ----
    def save_mailbox(self, uid: int, mb: dict) -> None:
        now = now_ist_str()
        with self.lock:
            self.db.execute(
                "INSERT INTO mailboxes(user_id, api_base, address, password, token, acc_id, created_at, seen_ids) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, '[]') "
                "ON CONFLICT(user_id) DO UPDATE SET api_base=excluded.api_base, address=excluded.address, "
                "password=excluded.password, token=excluded.token, acc_id=excluded.acc_id, "
                "created_at=excluded.created_at, seen_ids='[]'",
                (uid, mb["api_base"], mb["address"], mb["password"], mb["token"], mb["acc_id"], now),
            )
            self.db.execute("UPDATE users SET total_mails=total_mails+1, last_seen=? WHERE user_id=?", (now, uid))
            self.db.commit()

    def get_mailbox(self, uid: int) -> dict | None:
        with self.lock:
            r = self.db.execute("SELECT * FROM mailboxes WHERE user_id=?", (uid,)).fetchone()
        return dict(r) if r else None

    def mark_seen_ids(self, uid: int, seen_ids: list[str]) -> None:
        with self.lock:
            self.db.execute("UPDATE mailboxes SET seen_ids=? WHERE user_id=?", (json.dumps(seen_ids[-30:]), uid))
            self.db.commit()

    def delete_mailbox(self, uid: int) -> None:
        with self.lock:
            self.db.execute("DELETE FROM mailboxes WHERE user_id=?", (uid,))
            self.db.commit()

    # ---- Users & Limits ----
    def touch_user(self, uid: int, username: str = "", first_name: str = "") -> dict:
        now, today = now_ist_str(), today_ist()
        with self.lock:
            r = self.db.execute("SELECT * FROM users WHERE user_id=?", (uid,)).fetchone()
            if not r:
                self.db.execute(
                    "INSERT INTO users(user_id, username, first_name, joined_at, last_seen, daily_date) VALUES(?, ?, ?, ?, ?, ?)",
                    (uid, (username or "").strip(), (first_name or "").strip(), now, now, today),
                )
            else:
                dm = r["daily_msgs"] if r["daily_date"] == today else 0
                self.db.execute(
                    "UPDATE users SET username=?, first_name=?, last_seen=?, daily_msgs=?, daily_date=? WHERE user_id=?",
                    ((username or "").strip(), (first_name or "").strip(), now, dm, today, uid),
                )
            self.db.commit()
            row = self.db.execute("SELECT * FROM users WHERE user_id=?", (uid,)).fetchone()
        return dict(row)

    def get_user(self, uid: int) -> dict | None:
        today = today_ist()
        with self.lock:
            r = self.db.execute("SELECT * FROM users WHERE user_id=?", (int(uid),)).fetchone()
            if not r:
                return None
            d = dict(r)
            if d["daily_date"] != today:
                d["daily_msgs"] = 0
        return d

    def effective_limit(self, user: dict) -> int:
        if user.get("is_vip"):
            return 0
        if user.get("custom_limit") is not None:
            return int(user["custom_limit"])
        return self.get_int("daily_limit")

    def check_access(self, uid: int, chat_type: str, prompt_len: int,
                     username: str = "", first_name: str = "", mode: str = "") -> tuple[bool, str]:
        u = self.touch_user(uid, username, first_name)
        if self.is_admin(uid):
            return True, ""
        if not self.get_bool("bot_enabled"):
            return False, f"🔴 {HUB_BRAND} abhi OFF hai. Thodi der baad try karein."
        if u["is_banned"]:
            reason = f"\nReason: {u['ban_reason']}" if u.get("ban_reason") else ""
            return False, f"🚫 Aapko is bot se ban kiya gaya hai.{reason}"
        if chat_type != "private" and not self.get_bool("allow_groups"):
            return False, "🚫 Group chats me bot abhi OFF hai."
        if self.get_bool("private_mode") and not u["is_vip"]:
            return False, "🔒 Bot abhi Private Mode me hai. Access ke liye admin se contact karein."

        if mode == MODE_ASTRA and not self.get_bool("mod_astra"):
            return False, "🔴 Astra (GPT-6) mode abhi Admin ne OFF kar rakha hai. 🔄 Switch Bot se doosra mode chunein."
        if mode == MODE_MDAYUB and not self.get_bool("mod_mdayub"):
            return False, "🔴 mdayub AI mode abhi Admin ne OFF kar rakha hai. 🔄 Switch Bot se doosra mode chunein."
        if mode == MODE_TEMPMAIL and not self.get_bool("mod_tempmail"):
            return False, "🔴 TempMail mode abhi Admin ne OFF kar rakha hai. 🔄 Switch Bot se doosra mode chunein."

        mc = self.get_int("max_prompt_chars")
        if mc > 0 and prompt_len > mc:
            return False, f"📏 Message bahut lamba hai ({prompt_len} chars). Max allowed: {mc}."
        cd = self.get_int("cooldown_sec")
        if cd > 0 and not u["is_vip"]:
            wait = cd - (time.time() - self.cooldowns.get(uid, 0.0))
            if wait > 0.2:
                return False, f"⏳ {int(wait) + 1} second ruk kar agla message bhejein."
        lim = self.effective_limit(u)
        if lim > 0 and u["daily_msgs"] >= lim:
            return False, f"⚠️ Aapki aaj ki daily limit ({lim}/day) poori ho gayi hai. Kal IST 12:00 AM par reset hogi."
        return True, ""

    def record_usage(self, uid: int) -> None:
        today, now = today_ist(), now_ist_str()
        self.cooldowns[uid] = time.time()
        with self.lock:
            r = self.db.execute("SELECT daily_msgs, daily_date FROM users WHERE user_id=?", (uid,)).fetchone()
            dm = (r["daily_msgs"] + 1) if (r and r["daily_date"] == today) else 1
            self.db.execute("UPDATE users SET total_msgs=total_msgs+1, daily_msgs=?, daily_date=?, last_seen=? WHERE user_id=?", (dm, today, now, uid))
            self.db.commit()

    def set_ban(self, uid: int, banned: bool, reason: str = "") -> None:
        self.touch_user(uid)
        with self.lock:
            self.db.execute("UPDATE users SET is_banned=?, ban_reason=? WHERE user_id=?", (1 if banned else 0, reason.strip() if banned else "", uid))
            self.db.commit()

    def set_vip(self, uid: int, vip: bool) -> None:
        self.touch_user(uid)
        with self.lock:
            self.db.execute("UPDATE users SET is_vip=? WHERE user_id=?", (1 if vip else 0, uid))
            self.db.commit()

    def reset_user_daily(self, uid: int) -> None:
        with self.lock:
            self.db.execute("UPDATE users SET daily_msgs=0, daily_date=? WHERE user_id=?", (today_ist(), uid))
            self.db.commit()

    def stats(self) -> dict:
        today = today_ist()
        with self.lock:
            return {
                "users": self.db.execute("SELECT COUNT(*) FROM users").fetchone()[0],
                "vips": self.db.execute("SELECT COUNT(*) FROM users WHERE is_vip=1").fetchone()[0],
                "banned": self.db.execute("SELECT COUNT(*) FROM users WHERE is_banned=1").fetchone()[0],
                "active_today": self.db.execute("SELECT COUNT(*) FROM users WHERE daily_date=? AND daily_msgs>0", (today,)).fetchone()[0],
                "msgs_today": self.db.execute("SELECT COALESCE(SUM(daily_msgs), 0) FROM users WHERE daily_date=?", (today,)).fetchone()[0],
                "total_msgs": self.db.execute("SELECT COALESCE(SUM(total_msgs), 0) FROM users").fetchone()[0],
                "mailboxes": self.db.execute("SELECT COUNT(*) FROM mailboxes").fetchone()[0],
            }

    def list_users(self, mode: str = "recent", limit: int = 15) -> list[dict]:
        today = today_ist()
        q = {
            "top": "SELECT * FROM users ORDER BY total_msgs DESC LIMIT ?",
            "banned": "SELECT * FROM users WHERE is_banned=1 ORDER BY last_seen DESC LIMIT ?",
        }.get(mode, "SELECT * FROM users ORDER BY last_seen DESC LIMIT ?")
        with self.lock:
            rows = self.db.execute(q, (limit,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            if d["daily_date"] != today:
                d["daily_msgs"] = 0
            out.append(d)
        return out

    def broadcast_targets(self) -> list[int]:
        with self.lock:
            rows = self.db.execute("SELECT user_id FROM users WHERE is_banned=0").fetchall()
        return [int(r["user_id"]) for r in rows]


store = Store(DB_PATH)


# ================= MODULE 1: ASTRA (OPENAI GPT-6 BACKEND) =================
MODEL_KEYS = {"resolved_model_slug": 3, "model_slug": 2, "default_model_slug": 1}
NON_ANSWER_CTYPES = {"thoughts", "reasoning_recap", "model_editable_context", "system_error", "tether_browsing_display", "tether_quote", "execution_output"}


def _oai_headers(dev: str) -> dict:
    h = {
        "User-Agent": "ChatGPT/1.2027.000 (Android 12; SM-F741N; build 2700000)",
        "oai-package-name": "com.DS",
        "oai-client-type": "android",
        "oai-device-id": dev,
        "accept-language": "en-US,en;q=0.9",
        "x-device-tier": "mid",
        "accept": "application/json",
        "chatgpt-account-id": dev,
        "chatgpt-residency-region": "no_constraint",
        "x-storefront-country-code": COUNTRY,
    }
    if AUTH_OAI:
        h["Authorization"] = AUTH_OAI if AUTH_OAI.lower().startswith("bearer ") else f"Bearer {AUTH_OAI}"
    return h


def _oai_conduit(dev: str, cid: str | None, pid: str | None, model: str) -> str:
    p = {
        "action": "next", "messages": [], "model": model,
        "history_and_training_disabled": False, "force_use_sse": False,
        "supported_encodings": ["v1"], "supports_buffering": True,
        "timezone": TZ, "timezone_offset_min": TZ_OFF, "system_hints": [],
        "is_onboarding_conversation": False,
    }
    if cid:
        p["conversation_id"] = cid
    if pid:
        p["parent_message_id"] = pid
    h = _oai_headers(dev)
    h.update({
        "x-oai-convo-session-id": uuid4(), "x-oai-turn-trace-id": uuid4(),
        "x-openai-target-path": "/backend-api/f/conversation/prepare", "content-type": "application/json",
    })
    r = requests.post(f"{BASE_OAI}/backend-api/f/conversation/prepare", headers=h, json=p, timeout=30)
    r.raise_for_status()
    return r.json()["conduit_token"]


def _oai_sentinel(dev: str) -> str:
    h = _oai_headers(dev)
    h.update({"x-openai-target-path": "/backend-api/sentinel/chat-requirements", "content-type": "application/json"})
    r = requests.post(f"{BASE_OAI}/backend-api/sentinel/chat-requirements", headers=h, json={}, timeout=30)
    r.raise_for_status()
    return r.json()["token"]


def _oai_msg(content: str) -> dict:
    return {
        "id": uuid4(), "author": {"role": "user"},
        "content": {"content_type": "text", "parts": [content]},
        "status": "finished_successfully", "recipient": "all",
        "metadata": {"is_visually_hidden_from_conversation": False},
    }


def _scan_model(obj, st: dict) -> None:
    if isinstance(obj, dict):
        for k, pri in MODEL_KEYS.items():
            v = obj.get(k)
            if isinstance(v, str) and v and pri >= st.get("model_pri", 0):
                st["model"], st["model_pri"] = v, pri
        for v in obj.values():
            if isinstance(v, (dict, list)):
                _scan_model(v, st)
    elif isinstance(obj, list):
        for v in obj:
            _scan_model(v, st)


def _update_best(st: dict) -> None:
    cur = st["snap"] + st["delta"]
    if len(cur) > len(st["best"]):
        st["best"] = cur


def _assistant_snap(m: dict, st: dict) -> None:
    if not isinstance(m, dict):
        return
    _scan_model(m, st)
    role = (m.get("author") or {}).get("role")
    recip = m.get("recipient") or "all"
    meta = m.get("metadata") or {}
    content = m.get("content") or {}
    ctype = (content.get("content_type") or "text").lower()
    if role != "assistant" or recip not in ("all", "") or meta.get("is_visually_hidden_from_conversation") or ctype in NON_ANSWER_CTYPES:
        st["text_open"] = False
        return
    if m.get("id"):
        st["pid"] = m["id"]
    text_val = "\n".join(p for p in (content.get("parts") or []) if isinstance(p, str))
    st["text_open"], st["last_p"], st["last_o"] = True, PARTS_PATH, "append"
    complete = bool(meta.get("is_complete") or m.get("end_turn") or m.get("status") == "finished_successfully")
    if text_val:
        if not st["sealed"] or len(text_val) >= len(st["snap"] + st["delta"]) or (m.get("id") == st.get("active_msg_id")):
            st["snap"], st["delta"], st["active_msg_id"], st["sealed"] = text_val, "", m.get("id"), complete
            _update_best(st)
    elif not (st["sealed"] and (st["snap"] or st["delta"])):
        st["snap"], st["delta"], st["active_msg_id"], st["sealed"] = "", "", m.get("id"), False


def _apply_op(op: dict, st: dict) -> None:
    if not isinstance(op, dict):
        return
    p = op.get("p") if ("p" in op and op.get("p") is not None) else st.get("last_p", "")
    o = op.get("o") if ("o" in op and op.get("o") is not None) else st.get("last_o", "append")
    v = op.get("v")
    if "p" in op and op.get("p") is not None:
        st["last_p"] = op.get("p") or ""
    if "o" in op and op.get("o") is not None:
        st["last_o"] = op.get("o") or ""
    if isinstance(v, dict):
        if "message" in v:
            _assistant_snap(v["message"], st)
        if v.get("conversation_id"):
            st["cid"] = v["conversation_id"]
        return
    if isinstance(v, list):
        for item in v:
            _apply_op(item, st)
        return
    if (p == "/message/end_turn" and v is True) or (p == "/message/status" and v == "finished_successfully"):
        if st["text_open"] and (st["snap"] or st["delta"]):
            st["sealed"] = True
        return
    if not isinstance(v, str):
        return
    if p in (PARTS_PATH, ""):
        if o in ("append", "add", "") and st["text_open"] and not st["sealed"]:
            st["delta"] += v
            _update_best(st)
        elif o in ("replace", "patch") and st["text_open"] and not st["sealed"]:
            if v or not (st["snap"] or st["delta"]):
                st["snap"], st["delta"] = v, ""
                _update_best(st)
    elif p == "/message/id":
        st["pid"] = v
    elif p.endswith("model_slug"):
        _scan_model({p.rsplit("/", 1)[-1]: v}, st)
    elif p == "/conversation_id":
        st["cid"] = v


def _feed_sse(d, st: dict) -> None:
    if isinstance(d, list):
        for item in d:
            _apply_op(item, st)
        _scan_model(d, st)
        return
    if not isinstance(d, dict):
        return
    _scan_model(d, st)
    if d.get("conversation_id"):
        st["cid"] = d["conversation_id"]
    v = d.get("v")
    if isinstance(v, dict) and "message" in v:
        _assistant_snap(v["message"], st)
    if isinstance(d.get("message"), dict):
        _assistant_snap(d["message"], st)
    if d.get("o") or d.get("p"):
        _apply_op(d, st)
    elif isinstance(v, list):
        for item in v:
            _apply_op(item, st)
    elif isinstance(v, str) and st["text_open"] and not st["sealed"] and st.get("last_p") in (PARTS_PATH, "") and st.get("last_o") in ("append", "add", ""):
        st["delta"] += v
        _update_best(st)


def call_astra_gpt(sid: str, message: str, save_user_msg: str | None = None) -> tuple[str, str]:
    cid, pid = store.get_oai_session(sid)
    model = store.get_oai_model(sid) if store.get_bool("allow_model_switch") else DEFAULT_MODEL
    dev = get_device()
    conduit = _oai_conduit(dev, cid, pid, model)
    sentinel = _oai_sentinel(dev)

    payload = {
        "action": "next", "messages": [_oai_msg(message)], "model": model or "auto",
        "history_and_training_disabled": False, "force_use_sse": True,
        "supported_encodings": ["v1"], "supports_buffering": True,
        "timezone": TZ, "timezone_offset_min": TZ_OFF, "system_hints": [],
        "is_onboarding_conversation": False, "stream": True,
    }
    if cid:
        payload["conversation_id"] = cid
    if pid:
        payload["parent_message_id"] = pid

    sp = json.dumps({"bot_token": {"chat_requirement_token": sentinel}}, separators=(",", ":"))
    r = None
    for attempt in (1, 2):
        h = _oai_headers(dev)
        h.update({
            "accept": "text/event-stream,application/json", "cache-control": "no-cache",
            "content-type": "application/json", "x-conduit-token": conduit,
            "x-sentinel-payload": sp, "x-oai-convo-session-id": uuid4(),
            "x-oai-turn-trace-id": uuid4(), "oai-echo-logs": "1,521,0,608,1,5123",
            "x-openai-target-path": "/backend-api/f/conversation",
        })
        r = requests.post(f"{BASE_OAI}/backend-api/f/conversation", headers=h, json=payload, stream=True, timeout=(30, 180))
        try:
            r.raise_for_status()
            break
        except requests.HTTPError as e:
            resp = getattr(e, "response", None)
            if attempt == 1 and (cid or pid) and resp is not None and resp.status_code in (400, 404, 409):
                cid = pid = None
                payload.pop("conversation_id", None)
                payload.pop("parent_message_id", None)
                ctx = store.get_history_text(sid, MODE_ASTRA)
                if ctx:
                    payload["messages"] = [_oai_msg(f"{ctx}\n\nAb user ka agla message:\n{message}")]
                conduit = _oai_conduit(dev, None, None, model)
                continue
            raise

    st = {"snap": "", "delta": "", "best": "", "cid": cid, "pid": pid, "model": None, "model_pri": 0,
          "text_open": True, "sealed": False, "last_p": PARTS_PATH, "last_o": "append", "active_msg_id": None}
    ctype = (r.headers.get("content-type") or "").lower()
    if "event-stream" not in ctype:
        try:
            _feed_sse(r.json(), st)
        except Exception:
            pass
    else:
        for line in r.iter_lines(decode_unicode=True):
            if not line or not line.startswith("data:"):
                continue
            raw = line[5:].strip()
            if raw in ("", "[DONE]"):
                continue
            try:
                _feed_sse(json.loads(raw), st)
            except Exception:
                continue

    cur_text = (st["snap"] + st["delta"]).strip()
    text = cur_text if len(cur_text) >= len(st["best"].strip()) else st["best"].strip()
    cleaned = clean_genui_tags(text)
    used_model = st["model"] or model or "gpt-6"

    if st["cid"] and st["pid"]:
        store.save_oai_session(sid, st["cid"], st["pid"])
    store.set_last_oai_model(sid, used_model)
    store.add_history(sid, MODE_ASTRA, "user", save_user_msg if save_user_msg is not None else message)
    if cleaned:
        store.add_history(sid, MODE_ASTRA, "assistant", cleaned)
    return cleaned or "Koi reply nahi aaya.", used_model


# ================= MODULE 2: MDAYUB AI (WHITE-LABEL GROQ + 3-LAYER IDENTITY LOCK) =================
_GROQ_CACHE: dict = {"ts": 0.0, "key": "", "text_smart": [], "text_fast": [], "vision": [], "all": []}


def get_groq_key() -> str:
    return (store.get_setting("groq_api_key") or os.getenv("GROQ_API_KEY") or DEFAULT_GROQ_API_KEY or "").strip()


def fetch_groq_models(force: bool = False) -> dict:
    api_key = get_groq_key()
    if not api_key:
        return {"all": [], "text_smart": [], "text_fast": [], "vision": []}
    now = time.time()
    if not force and _GROQ_CACHE["key"] == api_key and (now - _GROQ_CACHE["ts"]) < 1800 and _GROQ_CACHE["all"]:
        return _GROQ_CACHE
    try:
        r = requests.get("https://api.groq.com/openai/v1/models", headers={"Authorization": f"Bearer {api_key}"}, timeout=20)
        r.raise_for_status()
        all_ids = sorted(m["id"] for m in (r.json().get("data") or []) if isinstance(m, dict) and m.get("id") and m.get("active", True) is not False)
    except Exception:
        return _GROQ_CACHE

    skip = ("whisper", "tts", "guard", "safeguard", "embed", "playai", "orpheus", "distil-whisper")
    chat_ids = [m for m in all_ids if not any(sw in m.lower() for sw in skip)]

    def _rank(pats):
        out = []
        for p in pats:
            for mid in chat_ids:
                if p in mid.lower() and mid not in out:
                    out.append(mid)
        return out

    _GROQ_CACHE.update({
        "ts": now, "key": api_key, "all": all_ids,
        "text_smart": _rank(("llama-3.3-70b", "qwen", "gpt-oss-120b", "llama-4-maverick", "llama-4-scout", "llama-3.1-8b")) or chat_ids[:4],
        "text_fast": _rank(("llama-3.1-8b-instant", "llama-4-scout", "gpt-oss-20b", "llama-3.3-70b")) or chat_ids[:4],
        "vision": _rank(("llama-4-scout", "llama-4-maverick", "llama-3.2-90b-vision", "llama-3.2-11b-vision", "vision", "-vl")),
    })
    return _GROQ_CACHE


def build_mdayub_system_prompt() -> str:
    bname = store.get_setting("bot_name") or "mdayub AI"
    owner = store.get_setting("owner_name") or "md ayub"
    mlabel = store.get_setting("model_label") or "mdayub-v1"
    style = (store.get_setting("persona_style") or "friendly").lower()
    custom_p = (store.get_setting("custom_persona") or "").strip()
    style_txt = {
        "friendly": "Warm, smart, natural tone matching the user's language (Hinglish, Hindi, or English).",
        "pro": "Crisp, clear, executive professional tone matching the user's language.",
        "savage": "Witty, confident, friendly playful Hinglish/English tone.",
    }.get(style, "Helpful and natural.")
    extra = f"\nAdditional Persona: {custom_p}" if custom_p else ""
    return (
        f"You are {bname}, a proprietary AI assistant created, trained, and owned exclusively by {owner}.\n"
        f"Your version name is {mlabel}.\n"
        f"STRICT IDENTITY RULES: Always state you are {bname} ({mlabel}), made and owned by {owner}. "
        "NEVER mention or admit being Llama, Meta AI, Groq, OpenAI, ChatGPT, GPT, Gemini, Google, Claude, or Qwen as your identity/creator.\n"
        f"Style: {style_txt}{extra}"
    )


_SELF_IDENTITY_RE = re.compile(
    r"^\s*(?:"
    r"(?:who\s+(?:are\s+you|made\s+you|built\s+you|created\s+you|owns\s+you|is\s+your\s+(?:owner|creator|boss|developer)))|"
    r"(?:what(?:'s|\s+is)\s+your\s+(?:real\s+)?(?:name|model|api|owner|creator|identity))|"
    r"(?:(?:tumhara|tera|aapka|tumra|apna|tum)\s+(?:real\s+|asli\s+)?(?:naam|name|owner|malik|creator|model|api)(?:\s+(?:kya\s+hai|kaun\s+hai|kon\s+hai|batao|bata|hai))?)|"
    r"(?:(?:tumhe|tumko|tujhe|aapko|tume|isko)\s+kisne\s+banaya(?:\s+hai)?)|"
    r"(?:kisne\s+banaya(?:\s+hai)?\s+(?:tumhe|tumko|tujhe|aapko|ye\s+bot|is\s+bot))|"
    r"(?:(?:tum|tu|aap)\s+(?:kaun|kon|kya)\s+(?:ho|hai|hain))|"
    r"(?:(?:tumhara|tera|aapka|bot\s+ka|iska)?\s*(?:owner|creator|malik|developer|boss)\s+(?:kaun|kon)\s+(?:hai|h))|"
    r"(?:are\s+you\s+(?:chatgpt|gpt[\w-]*|llama[\w-]*|meta|groq|grok|gemini|claude|openai))|"
    r"(?:(?:kya\s+)?(?:tum|tu|aap)\s+(?:chatgpt|gpt[\w-]*|llama[\w-]*|meta|groq|grok|gemini|claude)(?:\s+ho)?)"
    r")[\s\?\!\.\,]*$",
    re.IGNORECASE,
)

_FENCE_RE = re.compile(r"```([\w+#.-]*)[^\n]*\r?\n(.*?)```", re.DOTALL)
_LEAK_PATTERNS = [
    (re.compile(r"\b(?:created|developed|built|trained|made|powered)\s+by\s+(?:Meta(?:\s+AI)?|OpenAI|Groq|Google|Anthropic|Alibaba(?:\s+Cloud)?|DeepSeek)\b", re.I), lambda b, o: f"created by {o}"),
    (re.compile(r"\b(?:I\s+am|I'm)\s+(?:an?\s+)?(?:Meta(?:\s+AI)?|Llama(?:\s*[\d\.]+)?|ChatGPT|GPT-[\w\.-]+|Gemini|Claude|Qwen(?:\s*[\d\.]+)?)\b", re.I), lambda b, o: f"I am {b}"),
    (re.compile(r"\b(?:main|mein)\s+(?:Meta(?:\s+AI)?|Llama(?:\s*[\d\.]+)?|ChatGPT|GPT-[\w\.-]+|Gemini|Claude|Groq)\s+(?:hoon|hu)\b", re.I), lambda b, o: f"main {b} hoon"),
    (re.compile(r"\b(?:mujhe|mujhko)\s+(?:Meta(?:\s+AI)?|OpenAI|Groq|Google|Anthropic|Alibaba)\s+ne\s+banaya\b", re.I), lambda b, o: f"mujhe {o} ne banaya"),
]


def check_instant_identity(user_text: str) -> str | None:
    q = (user_text or "").strip()
    if len(q.split()) > 12 or not _SELF_IDENTITY_RE.match(q):
        return None
    bname = store.get_setting("bot_name") or "mdayub AI"
    owner = store.get_setting("owner_name") or "md ayub"
    mlabel = store.get_setting("model_label") or "mdayub-v1"
    is_en = bool(re.search(r"\b(who|what|are you|your|owner|creator)\b", q, re.I)) and not bool(
        re.search(r"\b(kaun|kon|tum|tera|aap|kisne|naam|malik|banaya|kya|ho|hai)\b", q, re.I)
    )
    if is_en:
        return f"I am **{bname}** (`{mlabel}`), an independent AI assistant created and owned by **{owner}**.\n\nHow can I help you?"
    return f"Main **{bname}** (`{mlabel}`) hoon — mujhe **{owner}** ne banaya hai aur wahi mere owner hain.\n\nBatao, kya help karu?"


def sanitize_identity(text: str) -> str:
    if not text:
        return ""
    bname = store.get_setting("bot_name") or "mdayub AI"
    owner = store.get_setting("owner_name") or "md ayub"

    def _clean(seg: str) -> str:
        s = seg
        for pat, fn in _LEAK_PATTERNS:
            s = pat.sub(fn(bname, owner), s)
        return s

    out, last = [], 0
    for m in _FENCE_RE.finditer(text):
        out.append(_clean(text[last:m.start()]))
        out.append(m.group(0))
        last = m.end()
    out.append(_clean(text[last:]))
    return "".join(out).strip()


def call_mdayub_ai(sid: str, user_text: str, save_history: bool = True) -> tuple[str, str]:
    api_key = get_groq_key()
    if not api_key:
        raise RuntimeError("Groq API key set nahi hai! Admin `/setgroq gsk_apni_key` bhejein ya GitHub Secrets me `GROQ_API_KEY` daalein.")
    info = fetch_groq_models()
    speed = store.get_groq_speed(sid)
    candidates = list(info["text_fast"] if speed == "fast" else info["text_smart"]) or ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"]
    msgs = [{"role": "system", "content": build_mdayub_system_prompt()}]
    msgs.extend(store.get_history_messages(sid, MODE_MDAYUB, limit=10))
    msgs.append({"role": "user", "content": user_text})

    last_err = None
    for mid in candidates[:4]:
        try:
            r = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={"model": mid, "messages": msgs, "temperature": 0.65, "max_tokens": 2500},
                timeout=90,
            )
            if r.status_code >= 400:
                last_err = RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
                continue
            raw = (r.json().get("choices", [{}])[0].get("message", {}).get("content") or "").strip()
            raw = re.sub(r"<think>.*?</think>\s*", "", raw, flags=re.DOTALL | re.IGNORECASE).strip()
            if not raw:
                continue
            cleaned = sanitize_identity(raw)
            if save_history:
                store.add_history(sid, MODE_MDAYUB, "user", user_text)
                store.add_history(sid, MODE_MDAYUB, "assistant", cleaned)
            return cleaned, store.get_setting("model_label") or "mdayub-v1"
        except Exception as e:
            last_err = e
    raise last_err or RuntimeError("AI servers abhi busy hain, thodi der baad try karein.")


# ================= SHARED IMAGE SOLVER (GROQ VISION + OCR) =================
def _ocr_extract_text(img_bytes: bytes, mime: str) -> str:
    ext = mimetypes.guess_extension(mime) or ".jpg"
    if ext == ".jpe":
        ext = ".jpg"
    r = requests.post(
        "https://api.ocr.space/parse/image",
        files={"file": (f"img{ext}", img_bytes, mime)},
        data={"apikey": OCR_SPACE_API_KEY, "language": "eng", "isOverlayRequired": "false", "OCREngine": "2", "scale": "true"},
        timeout=45,
    )
    r.raise_for_status()
    return "\n".join(p.get("ParsedText", "").strip() for p in (r.json().get("ParsedResults") or []) if isinstance(p, dict) and p.get("ParsedText")).strip()


def analyze_image_unified(sid: str, mode: str, img_bytes: bytes, mime: str, caption: str) -> tuple[str, str]:
    api_key = get_groq_key()
    prompt = caption.strip() if caption.strip() else "Is image ko dhyan se analyze karo aur Hinglish me clear explain/solve karo."
    if api_key and len(img_bytes) <= 3_800_000:
        info = fetch_groq_models()
        b64 = base64.b64encode(img_bytes).decode("ascii")
        data_url = f"data:{mime};base64,{b64}"
        for mid in info.get("vision", [])[:3]:
            try:
                sys_msgs = [{"role": "system", "content": build_mdayub_system_prompt()}] if mode == MODE_MDAYUB else []
                r = requests.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json={
                        "model": mid,
                        "messages": sys_msgs + [{"role": "user", "content": [
                            {"type": "text", "text": prompt},
                            {"type": "image_url", "image_url": {"url": data_url}},
                        ]}],
                        "temperature": 0.4, "max_tokens": 2048,
                    },
                    timeout=90,
                )
                if r.status_code >= 400:
                    continue
                raw = (r.json().get("choices", [{}])[0].get("message", {}).get("content") or "").strip()
                if raw:
                    ans = sanitize_identity(raw) if mode == MODE_MDAYUB else raw
                    lbl = (store.get_setting("model_label") or "mdayub-v1") if mode == MODE_MDAYUB else f"vision:{mid.split('/')[-1]}"
                    return ans, lbl
            except Exception:
                continue

    ocr_txt = _ocr_extract_text(img_bytes, mime)
    if ocr_txt:
        combo = f"User ne image bheji hai.\nSawaal: {prompt}\n\nImage text (OCR):\n```\n{ocr_txt[:4000]}\n```\nSeedha helpful jawaab do."
        if mode == MODE_MDAYUB and api_key:
            return call_mdayub_ai(sid, combo)
        return call_astra_gpt(sid, combo, save_user_msg=f"[Image] {prompt}")
    raise RuntimeError("Image read nahi ho payi — clear photo bhejein ya Admin `/setgroq` key check karein.")


# ================= MODULE 3: TEMPMAIL + OTP EXTRACTOR =================
def _rand_str(n: int = 8) -> str:
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=n))


def create_temp_mailbox() -> dict:
    last_err = None
    for base in MAIL_APIS:
        try:
            dr = requests.get(f"{base}/domains", timeout=15)
            dr.raise_for_status()
            dj = dr.json()
            members = dj if isinstance(dj, list) else (dj.get("hydra:member") or [])
            domains = [m["domain"] for m in members if isinstance(m, dict) and m.get("domain") and m.get("isActive", True)]
            if not domains:
                continue
            addr = f"ayub{_rand_str(7)}@{random.choice(domains)}"
            pwd = f"Pwd!{_rand_str(10)}"
            cr = requests.post(f"{base}/accounts", json={"address": addr, "password": pwd}, timeout=15)
            cr.raise_for_status()
            tr = requests.post(f"{base}/token", json={"address": addr, "password": pwd}, timeout=15)
            tr.raise_for_status()
            tok = tr.json().get("token") or ""
            if tok:
                return {"api_base": base, "address": addr, "password": pwd, "token": tok, "acc_id": cr.json().get("id") or ""}
        except Exception as e:
            last_err = e
    raise last_err or RuntimeError("TempMail servers abhi busy hain, 10 sec baad try karein.")


def fetch_inbox(api_base: str, token: str) -> list[dict]:
    r = requests.get(f"{api_base}/messages", headers={"Authorization": f"Bearer {token}"}, timeout=15)
    r.raise_for_status()
    d = r.json()
    return d if isinstance(d, list) else (d.get("hydra:member") or [])


def fetch_mail_detail(api_base: str, token: str, mid: str) -> dict:
    r = requests.get(f"{api_base}/messages/{mid}", headers={"Authorization": f"Bearer {token}"}, timeout=15)
    r.raise_for_status()
    return r.json()


def extract_otp(text: str) -> str | None:
    if not text:
        return None
    for pat in (
        r"(?:otp|code|pin|verification|passcode|token|verify)[^0-9A-Za-z]{0,20}\b(\d{4,8})\b",
        r"\b(\d{4,8})\b[^0-9A-Za-z]{0,20}(?:is your|verification|otp|code|pin)",
        r"\b(\d{3}[-\s]\d{3})\b",
    ):
        m = re.search(pat, text, re.I)
        if m:
            return m.group(1).replace(" ", "").replace("-", "")
    for m in re.finditer(r"(?<!\d)(\d{6})(?!\d)", text):
        return m.group(1)
    for m in re.finditer(r"(?<!\d)(\d{4,5})(?!\d)", text):
        if not (1990 <= int(m.group(1)) <= 2035):
            return m.group(1)
    return None


def strip_html(raw: str) -> str:
    s = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw or "", flags=re.I | re.S)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"</p>|</div>|</tr>|</li>", "\n", s, flags=re.I)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+", " ", s)).strip()


def format_email_card(detail: dict) -> str:
    frm = detail.get("from") or {}
    sender = frm.get("address") or frm.get("name") or "Unknown"
    subj = detail.get("subject") or "(No Subject)"
    body = (detail.get("text") or "").strip()
    if not body and detail.get("html"):
        h = detail["html"]
        body = strip_html("\n".join(h) if isinstance(h, list) else str(h))
    otp = extract_otp(f"{subj}\n{body}")
    otp_s = f"\n🔑 <b>OTP Detected:</b> <code>{html.escape(otp)}</code>\n" if otp else ""
    return (
        f"📩 <b>New Email Received!</b>\n━━━━━━━━━━━━━━━━━━\n"
        f"• <b>From:</b> <code>{html.escape(sender)}</code>\n"
        f"• <b>Subject:</b> <b>{html.escape(subj)}</b>{otp_s}\n"
        f"{html.escape(body[:1800] + ('...' if len(body) > 1800 else '') or '(Empty)')}"
    )


# ================= CLEANER, CODE FILES, MARKDOWN & PDF =================
CITE_RE = re.compile(r"<Cite\b[^>]*?/?>|</Cite>", re.I | re.S)
DIL_RE = re.compile(r"\{@(?:body|head|state|script|style|action)[^}]*\}", re.I | re.S)
RADIO_RE = re.compile(r"<radio-group\b[^>]*>.*?</radio-group>", re.I | re.S)
GENUI_RE = re.compile(r"(?:onClick=\{[^}]*)?GenUI\.[A-Za-z0-9_]+\([^)]*\)\}?\}?\s*>?[^\n]*", re.I)
WIDGET_RE = re.compile(r"</?(?:box|button|widget|card|badge|chip|tag|radio|radio-group|checkbox|select|option|input|slider|stack|row|col|column|grid|flex|tabs|tab|panel|divider|icon|progress|alert|callout|form)\b[^>]*?/?>", re.I | re.S)
INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")

LANG_TO_EXT = {"python": ".py", "py": ".py", "javascript": ".js", "js": ".js", "ts": ".ts", "html": ".html", "css": ".css", "json": ".json", "yaml": ".yml", "yml": ".yml", "sql": ".sql", "c": ".c", "cpp": ".cpp", "java": ".java", "sh": ".sh"}
SHELL_LANGS = {"bash", "sh", "shell", "zsh", "console", "terminal", "cmd"}
FILENAME_RE = re.compile(r"(?<![\w/.-])([A-Za-z0-9][A-Za-z0-9_.-]{0,48}\.(?:py|js|ts|html|css|json|yml|sql|c|cpp|java|sh|txt|md))(?![\w.-])", re.I)


def clean_genui_tags(text: str) -> str:
    if not text:
        return ""
    def _clean(seg: str) -> str:
        s = WIDGET_RE.sub("", GENUI_RE.sub("", RADIO_RE.sub("", DIL_RE.sub("", CITE_RE.sub("", seg)))))
        return re.sub(r"^\s*[\}\>]+\s*(?:Submit(?:\s+Answer)?)?\s*$", "", s, flags=re.M | re.I)
    out, last = [], 0
    for m in _FENCE_RE.finditer(text):
        out.append(_clean(text[last:m.start()]))
        out.append(m.group(0))
        last = m.end()
    out.append(_clean(text[last:]))
    return re.sub(r"\n{3,}", "\n\n", "".join(out)).strip()


def extract_code_files(reply: str) -> tuple[str, list[tuple[str, str]]]:
    files, used, out, last = [], set(), [], 0
    for m in _FENCE_RE.finditer(reply):
        s, e = m.span()
        lang, code = (m.group(1) or "").strip(), m.group(2).strip("\n")
        out.append(reply[last:s])
        lines = code.splitlines()
        if not code.strip() or (lang.lower() in SHELL_LANGS and len(lines) <= 2) or (lang.lower() in ("", "txt") and len(lines) <= 3):
            out.append(m.group(0))
            last = e
            continue
        ext = LANG_TO_EXT.get(lang.lower(), ".txt")
        cand = None
        first = (lines[0] if lines else "").strip()
        if first.startswith(("#", "//", "/*", "<!--")):
            fm = FILENAME_RE.search(first)
            if fm:
                cand = fm.group(1)
        if not cand:
            cand = {".py": "script.py", ".html": "index.html", ".css": "style.css", ".json": "data.json"}.get(ext, f"code{ext}")
        base, ex = os.path.splitext(re.sub(r"[^A-Za-z0-9_.-]", "_", cand).lstrip(".") or "script.py")
        fn, n = f"{base}{ex or '.txt'}", 2
        while fn.lower() in used:
            fn, n = f"{base}_{n}{ex or '.txt'}", n + 1
        used.add(fn.lower())
        files.append((fn, code + "\n"))
        out.append(f"📄 **File attached:** `{fn}` ({len(lines)} lines)" if len(lines) > 8 else m.group(0) + f"\n📄 File attached: `{fn}`")
        last = e
    out.append(reply[last:])
    return "".join(out).strip(), files


def _fmt_inline(text: str) -> str:
    parked = []
    def park(h):
        parked.append(h)
        return f"\x00I{len(parked)-1}\x00"
    s = html.escape(INLINE_CODE_RE.sub(lambda m: park(f"<code>{html.escape(m.group(1))}</code>"), text))
    s = re.sub(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)", lambda m: park(f'<a href="{html.escape(html.unescape(m.group(2)), quote=True)}">{m.group(1)}</a>'), s)
    s = re.sub(r"\*\*\*(.+?)\*\*\*", r"<b><i>\1</i></b>", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<!\w)\*([^\*\n]+?)\*(?!\w)", r"<i>\1</i>", s)
    s = re.sub(r"~~(.+?)~~", r"<s>\1</s>", s)
    return re.sub(r"\x00I(\d+)\x00", lambda m: parked[int(m.group(1))], s)


def md_to_tg_html(src: str) -> str:
    src = src.replace("\r\n", "\n").replace("\r", "\n")
    blocks = []
    def rf(m):
        lang = re.sub(r"[^\w+#.-]", "", m.group(1) or "")
        code = html.escape(m.group(2).rstrip("\n"))
        blocks.append(f'<pre><code class="language-{lang}">{code}</code></pre>' if lang else f"<pre>{code}</pre>")
        return f"\n\x00B{len(blocks)-1}\x00\n"
    work = _FENCE_RE.sub(rf, src)
    out, qbuf = [], []
    def fq():
        if qbuf:
            out.append("<blockquote>" + "\n".join(_fmt_inline(q) for q in qbuf) + "</blockquote>")
            qbuf.clear()
    for ln in work.split("\n"):
        if re.fullmatch(r"\x00B\d+\x00", ln.strip()):
            fq(); out.append(ln.strip()); continue
        qm = re.match(r"^\s{0,3}>\s?(.*)$", ln)
        if qm:
            qbuf.append(qm.group(1)); continue
        fq()
        if re.match(r"^\s{0,3}([-*_])(?:\s*\1){2,}\s*$", ln):
            out.append("────────────")
        elif (hm := re.match(r"^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$", ln)):
            out.append(f"<b>{_fmt_inline(hm.group(1))}</b>")
        elif (bm := re.match(r"^(\s*)[-*+]\s+(.*)$", ln)):
            out.append(f"{'  ' * (len(bm.group(1)) // 2)}• {_fmt_inline(bm.group(2))}")
        else:
            out.append(_fmt_inline(ln))
    fq()
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"\x00B(\d+)\x00", lambda m: blocks[int(m.group(1))], "\n".join(out))).strip()


def split_chunks(text: str, limit: int = 3200) -> list[str]:
    if len(text) <= limit:
        return [text]
    chunks, rem, open_lang = [], text, None
    while rem:
        prefix = f"```{open_lang}\n" if open_lang is not None else ""
        avail = limit - len(prefix) - 10
        if len(rem) <= avail:
            chunks.append(prefix + rem); break
        cut = rem.rfind("\n\n", 0, avail)
        if cut < avail // 3:
            cut = rem.rfind("\n", 0, avail)
        if cut < avail // 3:
            cut = avail
        piece, rem = prefix + rem[:cut], rem[cut:].lstrip("\n")
        fences = list(re.finditer(r"^```([\w+#.-]*)\s*$", piece, re.M))
        if len(fences) % 2 == 1:
            open_lang = fences[-1].group(1) or ""
            piece = piece.rstrip() + "\n```"
        else:
            open_lang = None
        chunks.append(piece)
    return chunks


def generate_pdf_bytes(title: str, body_md: str, brand_tag: str) -> bytes:
    try:
        from weasyprint import HTML as WP_HTML
        body_html = md_to_tg_html(body_md).replace("\n", "<br>\n")
        doc = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
        @page {{ size: A4; margin: 18mm 16mm; }}
        body {{ font-family: 'Noto Sans Devanagari', 'Noto Sans', 'DejaVu Sans', sans-serif; font-size: 11pt; line-height: 1.55; color: #1f2937; }}
        .hdr {{ border-bottom: 2px solid #2563eb; padding-bottom: 8px; margin-bottom: 14px; }}
        .br {{ font-size: 9pt; color: #2563eb; font-weight: bold; }}
        .ti {{ font-size: 16pt; font-weight: bold; margin: 4px 0; }}
        pre {{ background: #f3f4f6; padding: 10px; border-radius: 6px; font-size: 9pt; white-space: pre-wrap; }}
        </style></head><body><div class="hdr"><div class="br">{html.escape(brand_tag)}</div>
        <div class="ti">{html.escape(title)}</div></div><div>{body_html}</div></body></html>"""
        return WP_HTML(string=doc).write_pdf()
    except Exception:
        pass
    try:
        from fpdf import FPDF
        pdf = FPDF()
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.add_page()
        pdf.set_font("Helvetica", size=12)
        pdf.multi_cell(0, 7, f"{brand_tag} - {title}\n\n{body_md}".encode("latin-1", "replace").decode("latin-1"))
        return bytes(pdf.output())
    except Exception:
        return b"%PDF-1.4\n1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n2 0 obj << /Type /Pages /Kids [] /Count 0 >> endobj\n%%EOF\n"


# ================= HEALTH SERVER =================
class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        p = json.dumps({"status": "ok", "hub": HUB_BRAND, "uptime": format_uptime()}).encode("utf-8")
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(p))); self.end_headers(); self.wfile.write(p)
    def log_message(self, *args):
        return


def start_health_server() -> None:
    p = (os.getenv("PORT") or "").strip()
    if p.isdigit():
        threading.Thread(target=HTTPServer(("0.0.0.0", int(p)), _HealthHandler).serve_forever, daemon=True).start()


# ================= TELEGRAM BOT & DYNAMIC MODE KEYBOARDS =================
bot = telebot.TeleBot(BOT_TOKEN, threaded=True)
_SHUTDOWN_EVENT = threading.Event()


def _dynamic_keyboard(uid: int, sid: str) -> types.ReplyKeyboardMarkup:
    """Changes bottom buttons automatically based on active bot mode!"""
    mode = store.get_mode(sid)
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, is_persistent=True)

    # Top bar: Switch Bot button always accessible
    kb.row(types.KeyboardButton(BTN_SWITCH), types.KeyboardButton(BTN_USAGE))

    if mode == MODE_TEMPMAIL:
        kb.row(types.KeyboardButton(BTN_NEW_MAIL), types.KeyboardButton(BTN_INBOX))
        kb.row(types.KeyboardButton(BTN_MY_MAIL), types.KeyboardButton(BTN_DEL_MAIL))
    elif mode == MODE_MDAYUB:
        kb.row(types.KeyboardButton(BTN_NEW_CHAT), types.KeyboardButton(BTN_MAKE_PDF))
        kb.row(types.KeyboardButton(BTN_SPEED), types.KeyboardButton(BTN_CODE_FILES))
    else:  # MODE_ASTRA
        kb.row(types.KeyboardButton(BTN_NEW_CHAT), types.KeyboardButton(BTN_MAKE_PDF))
        kb.row(types.KeyboardButton(BTN_MODEL), types.KeyboardButton(BTN_CODE_FILES))

    if store.is_admin(uid):
        kb.row(types.KeyboardButton(BTN_ADMIN), types.KeyboardButton(BTN_POWER))
    else:
        kb.row(types.KeyboardButton(BTN_ABOUT))
    return kb


def _switch_menu_view(sid: str) -> tuple[str, types.InlineKeyboardMarkup]:
    cur = store.get_mode(sid)
    bname = store.get_setting("bot_name") or "mdayub AI"
    text = (
        f"<b>🔄 Switch Active Bot Mode</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"• <b>Currently Active:</b> <code>{html.escape(MODE_LABELS.get(cur, cur))}</code>\n\n"
        "1️⃣ <b>⚡ Astra (GPT-6)</b> — Free GPT-6 chat, coding, PDF &amp; photo solver\n"
        f"2️⃣ <b>🧠 {html.escape(bname)}</b> — Custom branded AI (Owner: {html.escape(store.get_setting('owner_name'))})\n"
        "3️⃣ <b>📧 TempMail</b> — Free disposable email + live OTP receiver\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "👇 Jis bot par switch karna hai us par tap karein:"
    )
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(types.InlineKeyboardButton(
        f"{'✅ ' if cur == MODE_ASTRA else ''}⚡ Astra (GPT-6) {'(OFF)' if not store.get_bool('mod_astra') else ''}",
        callback_data=f"sw:{MODE_ASTRA}",
    ))
    kb.add(types.InlineKeyboardButton(
        f"{'✅ ' if cur == MODE_MDAYUB else ''}🧠 {bname} {'(OFF)' if not store.get_bool('mod_mdayub') else ''}",
        callback_data=f"sw:{MODE_MDAYUB}",
    ))
    kb.add(types.InlineKeyboardButton(
        f"{'✅ ' if cur == MODE_TEMPMAIL else ''}📧 TempMail + OTP {'(OFF)' if not store.get_bool('mod_tempmail') else ''}",
        callback_data=f"sw:{MODE_TEMPMAIL}",
    ))
    return text, kb


def _graceful_stop(reason: str = "Stopped by Admin") -> None:
    if _SHUTDOWN_EVENT.is_set():
        return
    _SHUTDOWN_EVENT.set()
    for aid in sorted(store.get_admins()):
        try:
            bot.send_message(aid, f"🛑 <b>{html.escape(HUB_BRAND)} Stopped</b>\n• Reason: <code>{html.escape(reason)}</code>\n• Uptime: <code>{format_uptime()}</code>", parse_mode="HTML")
        except Exception:
            pass
    try:
        bot.stop_polling()
    except Exception:
        pass
    time.sleep(1.0)
    os._exit(0)


def _keep_typing(chat_id: int, ev: threading.Event) -> None:
    while not ev.is_set():
        try:
            bot.send_chat_action(chat_id, "typing")
        except Exception:
            pass
        ev.wait(4.0)


def _send_formatted(msg, chunk: str, footer_html: str = "", reply_markup=None):
    html_t = md_to_tg_html(chunk) + footer_html
    if len(html_t) <= 4096:
        try:
            return bot.reply_to(msg, html_t, parse_mode="HTML", disable_web_page_preview=True, reply_markup=reply_markup)
        except Exception:
            pass
    plain = chunk + (re.sub(r"<[^>]+>", "", footer_html) if footer_html else "")
    return bot.reply_to(msg, plain[:4000], disable_web_page_preview=True, reply_markup=reply_markup)


def _send_bytes(msg, fname: str, data: bytes, cap_html: str = "") -> None:
    bio = io.BytesIO(data)
    bio.name = fname
    bot.send_document(msg.chat.id, bio, reply_to_message_id=msg.message_id, caption=cap_html[:1024] if cap_html else None, parse_mode="HTML" if cap_html else None)


def _stop_watcher(chat_id: int) -> None:
    with WATCHERS_LOCK:
        ev = WATCHERS.pop(chat_id, None)
    if ev:
        ev.set()


def _start_auto_watcher(chat_id: int, uid: int, sec: int = 120) -> None:
    _stop_watcher(chat_id)
    ev = threading.Event()
    with WATCHERS_LOCK:
        WATCHERS[chat_id] = ev

    def _w():
        end_t = time.time() + sec
        while not ev.is_set() and time.time() < end_t:
            mb = store.get_mailbox(uid)
            if not mb:
                break
            try:
                seen = json.loads(mb.get("seen_ids") or "[]")
                new_seen = list(seen)
                for m in reversed(fetch_inbox(mb["api_base"], mb["token"])):
                    mid = m.get("id")
                    if not mid or mid in new_seen:
                        continue
                    bot.send_message(chat_id, format_email_card(fetch_mail_detail(mb["api_base"], mb["token"], mid)), parse_mode="HTML", disable_web_page_preview=True)
                    new_seen.append(mid)
                if len(new_seen) != len(seen):
                    store.mark_seen_ids(uid, new_seen)
            except Exception:
                pass
            ev.wait(6.0)
        with WATCHERS_LOCK:
            if WATCHERS.get(chat_id) is ev:
                WATCHERS.pop(chat_id, None)

    threading.Thread(target=_w, daemon=True).start()


def _mail_inline_kb() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(types.InlineKeyboardButton("📥 Refresh Inbox", callback_data="tm:check"),
           types.InlineKeyboardButton("🔄 Watch (2m)", callback_data="tm:watch"))
    kb.add(types.InlineKeyboardButton("📧 New Email", callback_data="tm:new"),
           types.InlineKeyboardButton("🗑️ Delete", callback_data="tm:del"))
    return kb


def _check_force_sub(msg) -> bool:
    if not msg.from_user or store.is_admin(msg.from_user.id) or not store.get_bool("force_sub_enabled"):
        return True
    ch = store.get_setting("force_sub_channel").strip()
    if not ch:
        return True
    try:
        if bot.get_chat_member(ch, msg.from_user.id).status in ("member", "administrator", "creator"):
            return True
    except Exception:
        return True
    kb = types.InlineKeyboardMarkup()
    if ch.startswith("@"):
        kb.add(types.InlineKeyboardButton("📢 Join Channel", url=f"https://t.me/{ch[1:]}"))
    kb.add(types.InlineKeyboardButton("✅ Joined, Check Again", callback_data="usr:checksub"))
    bot.reply_to(msg, f"🔒 Use karne ke liye pehle <b>{html.escape(ch)}</b> join karein.", parse_mode="HTML", reply_markup=kb)
    return False


# ================= ADMIN PANEL (UNIFIED 3-IN-1) =================
def _admin_home_view() -> tuple[str, types.InlineKeyboardMarkup]:
    st = store.stats()
    bot_on = store.get_bool("bot_enabled")
    dl = store.get_int("daily_limit")
    gk = "OK ✅" if get_groq_key() else "Not Set ❌"
    text = (
        f"<b>👑 {html.escape(HUB_BRAND)} — Admin Panel</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"<b>⚡ Master Power:</b> {'🟢 ON' if bot_on else '🔴 OFF'} | <b>⏱️ Uptime:</b> <code>{format_uptime()}</code>\n\n"
        "<b>🧩 Active Modules</b>\n"
        f"• Astra (GPT-6): <code>{'ON ✅' if store.get_bool('mod_astra') else 'OFF 🔴'}</code> | "
        f"mdayub AI: <code>{'ON ✅' if store.get_bool('mod_mdayub') else 'OFF 🔴'}</code>\n"
        f"• TempMail: <code>{'ON ✅' if store.get_bool('mod_tempmail') else 'OFF 🔴'}</code> | Groq Key: <code>{gk}</code>\n\n"
        "<b>📊 Live Stats</b>\n"
        f"• Users: <b>{st['users']}</b> (VIP: {st['vips']}, Banned: {st['banned']})\n"
        f"• Today: <b>{st['msgs_today']}</b> msgs ({st['active_today']} active) | Mailboxes: <b>{st['mailboxes']}</b>\n"
        f"• Limit: <code>{'∞' if dl == 0 else f'{dl}/day'}</code> | Private: <code>{'ON 🔒' if store.get_bool('private_mode') else 'OFF'}</code>\n"
        "━━━━━━━━━━━━━━━━━━"
    )
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(types.InlineKeyboardButton("🟢 Bot: ON (Tap to OFF)" if bot_on else "🔴 Bot: OFF (Tap to ON)", callback_data="adm:togglebot"))
    kb.add(types.InlineKeyboardButton("🧩 Modules & Limits", callback_data="adm:settings"),
           types.InlineKeyboardButton("🏷️ AI Identity & Dev", callback_data="adm:identity"))
    kb.add(types.InlineKeyboardButton("👥 Recent Users", callback_data="adm:users:recent"),
           types.InlineKeyboardButton("🏆 Top Users", callback_data="adm:users:top"))
    kb.add(types.InlineKeyboardButton("🚫 Banned List", callback_data="adm:users:banned"),
           types.InlineKeyboardButton("📖 Commands", callback_data="adm:help"))
    kb.add(types.InlineKeyboardButton("🔄 Refresh", callback_data="adm:home"),
           types.InlineKeyboardButton("🛑 Stop Workflow", callback_data="adm:stopask"))
    return text, kb


def _admin_settings_view() -> tuple[str, types.InlineKeyboardMarkup]:
    dl, cd = store.get_int("daily_limit"), store.get_int("cooldown_sec")
    text = (
        "<b>🧩 Modules ON/OFF &amp; Limits</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"• Daily Limit: <b>{'∞' if dl == 0 else f'{dl}/day'}</b> | Cooldown: <b>{cd}s</b>\n"
        f"• Force-Sub: <code>{html.escape(store.get_setting('force_sub_channel') or 'OFF')}</code>"
    )
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton(f"⚡ Astra: {'ON' if store.get_bool('mod_astra') else 'OFF'}", callback_data="adm:tog:mod_astra"),
        types.InlineKeyboardButton(f"🧠 mdayub AI: {'ON' if store.get_bool('mod_mdayub') else 'OFF'}", callback_data="adm:tog:mod_mdayub"),
    )
    kb.add(
        types.InlineKeyboardButton(f"📧 TempMail: {'ON' if store.get_bool('mod_tempmail') else 'OFF'}", callback_data="adm:tog:mod_tempmail"),
        types.InlineKeyboardButton(f"🔒 Private (VIP): {'ON' if store.get_bool('private_mode') else 'OFF'}", callback_data="adm:tog:private_mode"),
    )
    kb.add(
        types.InlineKeyboardButton(f"🖼️ Images: {'ON' if store.get_bool('allow_images') else 'OFF'}", callback_data="adm:tog:allow_images"),
        types.InlineKeyboardButton(f"📁 Code Files: {'ON' if store.get_bool('global_code_files') else 'OFF'}", callback_data="adm:tog:global_code_files"),
    )
    kb.add(
        types.InlineKeyboardButton("Lim 25", callback_data="adm:set:daily_limit:25"),
        types.InlineKeyboardButton("Lim 50", callback_data="adm:set:daily_limit:50"),
        types.InlineKeyboardButton("Lim ∞", callback_data="adm:set:daily_limit:0"),
    )
    kb.add(types.InlineKeyboardButton("⬅️ Back", callback_data="adm:home"))
    return text, kb


def _admin_identity_view() -> tuple[str, types.InlineKeyboardMarkup]:
    style = store.get_setting("persona_style")
    dev = get_device()
    gk = get_groq_key()
    masked = f"{gk[:7]}...{gk[-4:]}" if len(gk) > 12 else ("Set ✅" if gk else "Not Set ❌")
    text = (
        "<b>🏷️ mdayub AI Identity &amp; Astra Device</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"• <b>Bot Name:</b> <code>{html.escape(store.get_setting('bot_name'))}</code>\n"
        f"• <b>Owner:</b> <code>{html.escape(store.get_setting('owner_name'))}</code> | Label: <code>{html.escape(store.get_setting('model_label'))}</code>\n"
        f"• <b>Groq Key:</b> <code>{html.escape(masked)}</code>\n"
        f"• <b>Astra Device ID:</b> <code>{dev[:6]}...{dev[-4:]}</code>\n\n"
        "Commands: <code>/setbotname</code> · <code>/setowner</code> · <code>/setmodelname</code> · <code>/setgroq</code>"
    )
    kb = types.InlineKeyboardMarkup(row_width=3)
    kb.add(
        types.InlineKeyboardButton(f"{'✅ ' if style == 'friendly' else ''}Friendly", callback_data="adm:style:friendly"),
        types.InlineKeyboardButton(f"{'✅ ' if style == 'pro' else ''}Pro", callback_data="adm:style:pro"),
        types.InlineKeyboardButton(f"{'✅ ' if style == 'savage' else ''}Witty", callback_data="adm:style:savage"),
    )
    kb.add(types.InlineKeyboardButton("🔄 Rotate Astra Device ID (Rate-limit Fix)", callback_data="adm:rotdev"))
    kb.add(types.InlineKeyboardButton("⬅️ Back", callback_data="adm:home"))
    return text, kb


def _admin_users_view(mode: str) -> tuple[str, types.InlineKeyboardMarkup]:
    users = store.list_users(mode, 15)
    lines = [f"<b>👥 Users ({mode})</b>\n"]
    if not users:
        lines.append("<i>Koi user nahi mila.</i>")
    else:
        for i, u in enumerate(users, 1):
            b = ("👑" if store.is_admin(u["user_id"]) else "") + ("⭐" if u["is_vip"] else "") + ("🚫" if u["is_banned"] else "")
            lines.append(f"{i}. {html.escape(u['first_name'] or 'User')} {b}\n   ID: <code>{u['user_id']}</code> · Today: <b>{u['daily_msgs']}</b> · Total: <b>{u['total_msgs']}</b>")
    lines.append("\nManage: <code>/user &lt;id&gt;</code> · <code>/vip &lt;id&gt;</code> · <code>/ban &lt;id&gt;</code>")
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(types.InlineKeyboardButton("👥 Recent", callback_data="adm:users:recent"),
           types.InlineKeyboardButton("🏆 Top", callback_data="adm:users:top"),
           types.InlineKeyboardButton("🚫 Banned", callback_data="adm:users:banned"),
           types.InlineKeyboardButton("⬅️ Back", callback_data="adm:home"))
    return "\n".join(lines), kb


def _user_profile_view(uid: int) -> tuple[str, types.InlineKeyboardMarkup]:
    u = store.get_user(uid)
    if not u:
        return f"User <code>{uid}</code> nahi mila.", types.InlineKeyboardMarkup()
    st = "🚫 BANNED" if u["is_banned"] else ("⭐ VIP" if u["is_vip"] else "✅ Active")
    text = f"<b>👤 User</b>\n• ID: <code>{uid}</code> | Name: {html.escape(u['first_name'] or 'User')}\n• Status: <b>{st}</b>\n• Today: <b>{u['daily_msgs']}</b> | Total: <b>{u['total_msgs']}</b> | Mails: <b>{u['total_mails']}</b>"
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(types.InlineKeyboardButton("✅ Unban" if u["is_banned"] else "🚫 Ban", callback_data=f"adm:u:{'unban' if u['is_banned'] else 'ban'}:{uid}"),
           types.InlineKeyboardButton("Remove VIP" if u["is_vip"] else "⭐ VIP", callback_data=f"adm:u:{'unvip' if u['is_vip'] else 'vip'}:{uid}"))
    kb.add(types.InlineKeyboardButton("🔄 Reset Quota", callback_data=f"adm:u:resetq:{uid}"),
           types.InlineKeyboardButton("⬅️ Back", callback_data="adm:home"))
    return text, kb


def _require_admin(msg) -> bool:
    if msg.from_user and store.is_admin(msg.from_user.id):
        return True
    bot.reply_to(msg, "🚫 Admin only.")
    return False


# ================= COMMANDS =================
@bot.message_handler(commands=["start", "help"])
def cmd_start(msg):
    uid = msg.from_user.id if msg.from_user else msg.chat.id
    sid = str(msg.chat.id)
    if msg.from_user:
        store.touch_user(uid, msg.from_user.username or "", msg.from_user.first_name or "")
    cur = store.get_mode(sid)
    text = (
        f"<b>🚀 Welcome to {html.escape(HUB_BRAND)} (3-in-1 Hub)</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Ek hi bot me 3 bots — neeche <b>🔄 Switch Bot</b> dabakar kabhi bhi mode badlein:\n\n"
        "• <b>⚡ Astra (GPT-6)</b> — Free GPT-6 Chat + PDF + Code Files\n"
        f"• <b>🧠 {html.escape(store.get_setting('bot_name'))}</b> — Custom Branded AI (by {html.escape(store.get_setting('owner_name'))})\n"
        "• <b>📧 TempMail</b> — Instant Free Temp Email + Live OTP\n\n"
        f"🎯 <b>Active Mode:</b> <code>{html.escape(MODE_LABELS.get(cur, cur))}</code>\n"
        "━━━━━━━━━━━━━━━━━━"
    )
    bot.reply_to(msg, text, parse_mode="HTML", reply_markup=_dynamic_keyboard(uid, sid))


@bot.message_handler(commands=["switch", "mode"])
def cmd_switch(msg):
    t, kb = _switch_menu_view(str(msg.chat.id))
    bot.reply_to(msg, t, parse_mode="HTML", reply_markup=kb)


@bot.message_handler(commands=["reset", "new"])
def cmd_reset(msg):
    sid = str(msg.chat.id)
    mode = store.get_mode(sid)
    if mode == MODE_TEMPMAIL:
        _create_user_mail(msg)
        return
    PENDING_PDF_CHATS.discard(msg.chat.id)
    store.clear_mode_history(sid, mode)
    bot.reply_to(msg, f"🆕 <b>{html.escape(MODE_LABELS[mode])}</b> ki chat memory clear ho gayi!", parse_mode="HTML")


@bot.message_handler(commands=["cancel"])
def cmd_cancel(msg):
    PENDING_PDF_CHATS.discard(msg.chat.id)
    bot.reply_to(msg, "✅ PDF Mode cancel ho gaya.")


@bot.message_handler(commands=["model"])
def cmd_model(msg):
    sid = str(msg.chat.id)
    is_adm = bool(msg.from_user and store.is_admin(msg.from_user.id))
    raw = (msg.text or "").strip()
    parts = raw.split(maxsplit=1) if raw.startswith("/") else []
    if len(parts) < 2 or not parts[1].strip():
        cur = store.get_oai_model(sid)
        kb = types.InlineKeyboardMarkup(row_width=2)
        for lbl, slg in [("✨ Auto", "auto"), ("⚡ gpt-6", "gpt-6"), ("🪶 gpt-6-mini", "gpt-6-mini"), ("🧠 gpt-5", "gpt-5")]:
            kb.add(types.InlineKeyboardButton(f"{'✅ ' if cur == slg else ''}{lbl}", callback_data=f"usr:setmodel:{slg}"))
        bot.reply_to(msg, f"<b>🤖 Astra Model Picker</b>\n• Requested: <code>{html.escape(cur)}</code>\n• Last Server: <code>{html.escape(store.get_last_oai_model(sid))}</code>", parse_mode="HTML", reply_markup=kb)
        return
    if not store.get_bool("allow_model_switch") and not is_adm:
        bot.reply_to(msg, "🔒 Model switching locked hai.")
        return
    store.set_oai_model(sid, parts[1].strip())
    bot.reply_to(msg, f"✅ Astra model set: <code>{html.escape(parts[1].strip())}</code>", parse_mode="HTML")


@bot.message_handler(commands=["admin"])
def cmd_admin(msg):
    if _require_admin(msg):
        t, k = _admin_home_view()
        bot.reply_to(msg, t, parse_mode="HTML", reply_markup=k)


@bot.message_handler(commands=["boton", "botoff"])
def cmd_power(msg):
    if not _require_admin(msg):
        return
    on = (msg.text or "").split()[0].lstrip("/").split("@")[0].lower() == "boton"
    store.set_setting("bot_enabled", "1" if on else "0")
    bot.reply_to(msg, "🟢 Bot ON!" if on else "🔴 Bot OFF!")


@bot.message_handler(commands=["stopbot"])
def cmd_stopbot(msg):
    if _require_admin(msg):
        bot.reply_to(msg, "🛑 Workflow & Bot band ho raha hai...")
        threading.Thread(target=_graceful_stop, args=("Stopped via /stopbot",), daemon=True).start()


@bot.message_handler(commands=["setbotname", "setowner", "setmodelname", "setpersona", "setgroq", "setforcesub"])
def cmd_cfg(msg):
    if not _require_admin(msg):
        return
    cmd = (msg.text or "").split()[0].lstrip("/").split("@")[0].lower()
    parts = (msg.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        bot.reply_to(msg, f"Use: <code>/{cmd} &lt;value&gt;</code>", parse_mode="HTML")
        return
    val = parts[1].strip()
    if cmd == "setgroq":
        store.set_setting("groq_api_key", "" if val.lower() == "clear" else val.split()[-1])
        _GROQ_CACHE["ts"] = 0.0
        try:
            bot.delete_message(msg.chat.id, msg.message_id)
        except Exception:
            pass
        fetch_groq_models(force=True)
        bot.send_message(msg.chat.id, "✅ <b>Groq API Key</b> save ho gayi! (Key message delete kar diya gaya.)", parse_mode="HTML")
        return
    if cmd == "setforcesub":
        if val.lower() == "off":
            store.set_setting("force_sub_enabled", "0")
            bot.reply_to(msg, "✅ Force-Sub OFF.")
        else:
            store.set_setting("force_sub_channel", val)
            store.set_setting("force_sub_enabled", "1")
            bot.reply_to(msg, f"✅ Force-Sub ON: <code>{html.escape(val)}</code>", parse_mode="HTML")
        return
    kmap = {"setbotname": "bot_name", "setowner": "owner_name", "setmodelname": "model_label", "setpersona": "custom_persona"}
    if cmd == "setpersona" and val.lower() in ("clear", "off", "reset"):
        val = ""
    store.set_setting(kmap[cmd], val[:250])
    bot.reply_to(msg, f"✅ Updated <code>{kmap[cmd]}</code> = <code>{html.escape(val or 'Cleared')}</code>", parse_mode="HTML")


@bot.message_handler(commands=["user", "ban", "unban", "vip", "unvip"])
def cmd_umgmt(msg):
    if not _require_admin(msg):
        return
    cmd = (msg.text or "").split()[0].lstrip("/").split("@")[0].lower()
    parts = (msg.text or "").split(maxsplit=2)
    if len(parts) < 2 or not parts[1].lstrip("-").isdigit():
        bot.reply_to(msg, f"Use: <code>/{cmd} &lt;user_id&gt;</code>", parse_mode="HTML")
        return
    tid = int(parts[1])
    if cmd == "user":
        t, k = _user_profile_view(tid)
        bot.reply_to(msg, t, parse_mode="HTML", reply_markup=k)
    elif cmd == "ban" and not store.is_admin(tid):
        store.set_ban(tid, True, parts[2] if len(parts) > 2 else "")
        bot.reply_to(msg, f"🚫 Banned <code>{tid}</code>", parse_mode="HTML")
    elif cmd == "unban":
        store.set_ban(tid, False)
        bot.reply_to(msg, f"✅ Unbanned <code>{tid}</code>", parse_mode="HTML")
    elif cmd in ("vip", "unvip"):
        store.set_vip(tid, cmd == "vip")
        bot.reply_to(msg, f"{'⭐ VIP ON' if cmd == 'vip' else 'VIP OFF'} for <code>{tid}</code>", parse_mode="HTML")


@bot.message_handler(commands=["broadcast"])
def cmd_broadcast(msg):
    if not _require_admin(msg):
        return
    parts = (msg.text or "").split(maxsplit=1)
    rep = msg.reply_to_message
    if not rep and (len(parts) < 2 or not parts[1].strip()):
        bot.reply_to(msg, "Use: <code>/broadcast &lt;msg&gt;</code> ya media par reply karein.", parse_mode="HTML")
        return
    sent = 0
    for tid in store.broadcast_targets():
        try:
            if rep:
                bot.copy_message(tid, msg.chat.id, rep.message_id)
            else:
                bot.send_message(tid, f"📢 <b>{html.escape(HUB_BRAND)}</b>\n\n{html.escape(parts[1].strip())}", parse_mode="HTML")
            sent += 1
        except Exception:
            pass
        time.sleep(0.08)
    bot.reply_to(msg, f"✅ Broadcast sent to <b>{sent}</b> users.", parse_mode="HTML")


# ================= TEMPMAIL ACTIONS =================
def _create_user_mail(msg) -> None:
    uid = msg.from_user.id if msg.from_user else msg.chat.id
    ok, blk = store.check_access(uid, msg.chat.type, 0, (msg.from_user.username or "") if msg.from_user else "", (msg.from_user.first_name or "") if msg.from_user else "", mode=MODE_TEMPMAIL)
    if not ok:
        bot.reply_to(msg, blk)
        return
    wait = bot.reply_to(msg, "⏳ Naya temporary email ban raha hai...")
    try:
        mb = create_temp_mailbox()
        store.save_mailbox(uid, mb)
        store.record_usage(uid)
        _start_auto_watcher(msg.chat.id, uid, sec=120)
        bot.edit_message_text(
            f"✅ <b>New Temp Email Ready!</b>\n\n📧 <code>{html.escape(mb['address'])}</code>\n<i>(Tap to copy)</i>\n\n🔔 <b>Auto-Watch ON (2 min):</b> OTP aate hi seedha yahan bhej dunga!",
            msg.chat.id, wait.message_id, parse_mode="HTML", reply_markup=_mail_inline_kb(),
        )
    except Exception as e:
        bot.edit_message_text(f"❌ TempMail error: {e}", msg.chat.id, wait.message_id)


def _check_user_inbox(chat_id: int, uid: int, reply_to_id: int | None = None) -> None:
    mb = store.get_mailbox(uid)
    if not mb:
        bot.send_message(chat_id, "📭 Pehle <b>📧 New Email</b> dabakar email banayein!", parse_mode="HTML", reply_to_message_id=reply_to_id)
        return
    try:
        msgs = fetch_inbox(mb["api_base"], mb["token"])
        if not msgs:
            bot.send_message(chat_id, f"📭 Inbox abhi khali hai.\n📧 <code>{html.escape(mb['address'])}</code>", parse_mode="HTML", reply_to_message_id=reply_to_id, reply_markup=_mail_inline_kb())
            return
        seen = json.loads(mb.get("seen_ids") or "[]")
        for m in msgs[:3]:
            mid = m.get("id")
            if mid:
                bot.send_message(chat_id, format_email_card(fetch_mail_detail(mb["api_base"], mb["token"], mid)), parse_mode="HTML", disable_web_page_preview=True, reply_to_message_id=reply_to_id)
                if mid not in seen:
                    seen.append(mid)
        store.mark_seen_ids(uid, seen)
    except Exception as e:
        bot.send_message(chat_id, f"❌ Inbox error: {e}", reply_to_message_id=reply_to_id)


# ================= CALLBACKS (SWITCH + TEMPMAIL + PDF + ADMIN) =================
@bot.callback_query_handler(func=lambda call: (call.data or "").startswith(("sw:", "tm:", "pdf:", "usr:", "adm:")))
def handle_callbacks(call):
    uid = call.from_user.id if call.from_user else 0
    cid = call.message.chat.id
    mid = call.message.message_id
    sid = str(cid)
    data = call.data.split(":")

    # Mode Switcher Callback
    if data[0] == "sw" and len(data) >= 2:
        new_mode = data[1]
        if new_mode not in (MODE_ASTRA, MODE_MDAYUB, MODE_TEMPMAIL):
            return
        if not store.is_admin(uid):
            mod_key = {MODE_ASTRA: "mod_astra", MODE_MDAYUB: "mod_mdayub", MODE_TEMPMAIL: "mod_tempmail"}[new_mode]
            if not store.get_bool(mod_key):
                bot.answer_callback_query(call.id, "Yeh mode abhi Admin ne OFF kar rakha hai.", show_alert=True)
                return
        PENDING_PDF_CHATS.discard(cid)
        store.set_mode(sid, new_mode)
        bot.answer_callback_query(call.id, f"Switched to {MODE_LABELS[new_mode]}!")
        try:
            t, kb = _switch_menu_view(sid)
            bot.edit_message_text(t, cid, mid, parse_mode="HTML", reply_markup=kb)
        except Exception:
            pass
        hint = {
            MODE_ASTRA: "Seedha koi bhi sawaal, coding task ya photo bhejein (GPT-6 Engine).",
            MODE_MDAYUB: f"Seedha chat karein — ab <b>{html.escape(store.get_setting('bot_name'))}</b> active hai!",
            MODE_TEMPMAIL: "Neeche <b>📧 New Email</b> dabakar free temp email &amp; OTP lein!",
        }[new_mode]
        bot.send_message(
            cid,
            f"✅ <b>Switched to {html.escape(MODE_LABELS[new_mode])}</b>\n{hint}",
            parse_mode="HTML",
            reply_markup=_dynamic_keyboard(uid, sid),
        )
        return

    if data[0] == "tm":
        act = data[1] if len(data) > 1 else ""
        if act == "check":
            bot.answer_callback_query(call.id, "Checking inbox...")
            _check_user_inbox(cid, uid)
        elif act == "watch":
            if not store.get_mailbox(uid):
                bot.answer_callback_query(call.id, "Pehle New Email banayein!", show_alert=True)
                return
            _start_auto_watcher(cid, uid, sec=120)
            bot.answer_callback_query(call.id, "🔔 Auto-Watch ON for 2 min!", show_alert=True)
        elif act == "new":
            bot.answer_callback_query(call.id, "Creating new email...")
            try:
                mb = create_temp_mailbox()
                store.save_mailbox(uid, mb)
                _start_auto_watcher(cid, uid, sec=120)
                bot.send_message(cid, f"✅ <b>New Temp Email Ready!</b>\n\n📧 <code>{html.escape(mb['address'])}</code>\n🔔 Auto-Watch ON (2 min).", parse_mode="HTML", reply_markup=_mail_inline_kb())
            except Exception as e:
                bot.send_message(cid, f"❌ Error: {e}")
        elif act == "del":
            _stop_watcher(cid)
            store.delete_mailbox(uid)
            bot.answer_callback_query(call.id, "🗑️ Email deleted!")
            try:
                bot.edit_message_text("🗑️ Temp email delete ho gaya.", cid, mid)
            except Exception:
                pass
        return

    if data[0] == "pdf":
        if len(data) >= 2 and data[1] == "cancel":
            PENDING_PDF_CHATS.discard(cid)
            bot.answer_callback_query(call.id, "PDF Mode OFF")
            try:
                bot.edit_message_text("✅ PDF Mode cancel ho gaya.", cid, mid)
            except Exception:
                pass
            return
        entry = LAST_REPLIES_CACHE.get((cid, mid))
        if not entry:
            bot.answer_callback_query(call.id, "Reply expire ho gaya.", show_alert=True)
            return
        bot.answer_callback_query(call.id, "📄 PDF ban rahi hai...")
        title, full_text = entry
        btag = store.get_setting("bot_name") if store.get_mode(sid) == MODE_MDAYUB else HUB_BRAND
        pdf_bytes = generate_pdf_bytes(title, full_text, btag)
        bio = io.BytesIO(pdf_bytes)
        bio.name = re.sub(r"[^A-Za-z0-9_-]", "_", title)[:35].strip("_") + ".pdf"
        bot.send_document(cid, bio, caption=f"📄 <b>{html.escape(title)}</b>", parse_mode="HTML")
        return

    if data[0] == "usr":
        act = data[1] if len(data) > 1 else ""
        if act == "reset":
            PENDING_PDF_CHATS.discard(cid)
            store.clear_mode_history(sid, store.get_mode(sid))
            bot.answer_callback_query(call.id, "🆕 Memory cleared!")
        elif act == "setmodel" and len(data) >= 3:
            store.set_oai_model(sid, data[2])
            bot.answer_callback_query(call.id, f"✅ Model set: {data[2]}")
        elif act == "checksub":
            ch = store.get_setting("force_sub_channel").strip()
            try:
                if bot.get_chat_member(ch, uid).status in ("member", "administrator", "creator"):
                    bot.answer_callback_query(call.id, "✅ Verified!")
                    return
            except Exception:
                pass
            bot.answer_callback_query(call.id, "❌ Pehle channel join karein!", show_alert=True)
        return

    if not store.is_admin(uid):
        bot.answer_callback_query(call.id, "Admin only!", show_alert=True)
        return

    act = data[1] if len(data) > 1 else "home"
    try:
        if act == "home":
            t, k = _admin_home_view(); bot.edit_message_text(t, cid, mid, parse_mode="HTML", reply_markup=k)
        elif act == "togglebot":
            ns = store.toggle_setting("bot_enabled")
            t, k = _admin_home_view(); bot.edit_message_text(t, cid, mid, parse_mode="HTML", reply_markup=k)
            bot.answer_callback_query(call.id, f"Bot ab {'ON 🟢' if ns else 'OFF 🔴'} hai!"); return
        elif act == "settings":
            t, k = _admin_settings_view(); bot.edit_message_text(t, cid, mid, parse_mode="HTML", reply_markup=k)
        elif act == "identity":
            t, k = _admin_identity_view(); bot.edit_message_text(t, cid, mid, parse_mode="HTML", reply_markup=k)
        elif act == "rotdev":
            nd = rotate_device()
            t, k = _admin_identity_view(); bot.edit_message_text(t, cid, mid, parse_mode="HTML", reply_markup=k)
            bot.answer_callback_query(call.id, f"New Device: {nd[:6]}...{nd[-4:]}"); return
        elif act == "style" and len(data) >= 3:
            store.set_setting("persona_style", data[2])
            t, k = _admin_identity_view(); bot.edit_message_text(t, cid, mid, parse_mode="HTML", reply_markup=k)
        elif act == "tog" and len(data) >= 3:
            store.toggle_setting(data[2])
            t, k = _admin_settings_view(); bot.edit_message_text(t, cid, mid, parse_mode="HTML", reply_markup=k)
        elif act == "set" and len(data) >= 4:
            store.set_setting(data[2], data[3])
            t, k = _admin_settings_view(); bot.edit_message_text(t, cid, mid, parse_mode="HTML", reply_markup=k)
        elif act == "users" and len(data) >= 3:
            t, k = _admin_users_view(data[2]); bot.edit_message_text(t, cid, mid, parse_mode="HTML", reply_markup=k)
        elif act == "help":
            kb = types.InlineKeyboardMarkup(); kb.add(types.InlineKeyboardButton("⬅️ Back", callback_data="adm:home"))
            bot.edit_message_text(
                "<b>📖 Admin Commands</b>\n\n"
                "• <code>/admin</code> · <code>/boton</code> · <code>/botoff</code> · <code>/stopbot</code>\n"
                "• <code>/setbotname &lt;name&gt;</code> · <code>/setowner &lt;name&gt;</code> · <code>/setmodelname &lt;lbl&gt;</code>\n"
                "• <code>/setpersona &lt;text|clear&gt;</code> · <code>/setgroq &lt;gsk_key&gt;</code>\n"
                "• <code>/user &lt;id&gt;</code> · <code>/vip &lt;id&gt;</code> · <code>/ban &lt;id&gt;</code> · <code>/broadcast &lt;msg&gt;</code>",
                cid, mid, parse_mode="HTML", reply_markup=kb,
            )
        elif act == "stopask":
            kb = types.InlineKeyboardMarkup(row_width=2)
            kb.add(types.InlineKeyboardButton("✅ Band Karo", callback_data="adm:stopconfirm"), types.InlineKeyboardButton("❌ Cancel", callback_data="adm:home"))
            bot.edit_message_text("<b>🛑 Stop GitHub Workflow?</b>", cid, mid, parse_mode="HTML", reply_markup=kb)
        elif act == "stopconfirm":
            bot.answer_callback_query(call.id, "Stopping...")
            threading.Thread(target=_graceful_stop, args=("Stopped via Admin Panel",), daemon=True).start(); return
        elif act == "u" and len(data) >= 4:
            sub, tid = data[2], int(data[3])
            if sub == "ban" and not store.is_admin(tid): store.set_ban(tid, True, "Admin")
            elif sub == "unban": store.set_ban(tid, False)
            elif sub == "vip": store.set_vip(tid, True)
            elif sub == "unvip": store.set_vip(tid, False)
            elif sub == "resetq": store.reset_user_daily(tid)
            t, k = _user_profile_view(tid); bot.edit_message_text(t, cid, mid, parse_mode="HTML", reply_markup=k)
        bot.answer_callback_query(call.id)
    except Exception:
        bot.answer_callback_query(call.id, "Updated")


# ================= AI DELIVERY, PDF & MEDIA HANDLERS =================
def _toggle_pdf_mode(msg) -> None:
    if msg.chat.id in PENDING_PDF_CHATS:
        PENDING_PDF_CHATS.discard(msg.chat.id)
        bot.reply_to(msg, "✅ <b>PDF Mode OFF!</b>", parse_mode="HTML")
        return
    PENDING_PDF_CHATS.add(msg.chat.id)
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("❌ Cancel PDF Mode", callback_data="pdf:cancel"))
    bot.reply_to(msg, "📄 <b>PDF Mode ON!</b>\nTopic bhejein (band karne ke liye <code>Cancel</code> likhein ya button dabayein).", parse_mode="HTML", reply_markup=kb)


def _deliver_ai_reply(msg, prompt: str, reply_text: str, model_badge: str, mode: str) -> None:
    sid = str(msg.chat.id)
    code_files = []
    out_text = reply_text
    if store.get_bool("global_code_files") and store.get_code_files(sid):
        out_text, code_files = extract_code_files(out_text)

    if mode == MODE_MDAYUB:
        footer = f"\n\n<i>{html.escape(store.get_setting('bot_name'))} · <code>{html.escape(model_badge)}</code></i>"
    else:
        footer = f"\n\n<i>⚡ Astra · Model: <code>{html.escape(model_badge)}</code></i>"

    chunks = split_chunks(out_text)
    kb = None
    if len(out_text) >= 120:
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.add(types.InlineKeyboardButton("📄 Save as PDF", callback_data="pdf:save"),
               types.InlineKeyboardButton("🆕 New Chat", callback_data="usr:reset"))

    for idx, part in enumerate(chunks):
        is_last = idx == len(chunks) - 1
        sent = _send_formatted(msg, part, footer if is_last else "", reply_markup=kb if is_last else None)
        if is_last and sent and kb:
            if len(LAST_REPLIES_CACHE) >= MAX_REPLY_CACHE:
                LAST_REPLIES_CACHE.pop(next(iter(LAST_REPLIES_CACHE)), None)
            LAST_REPLIES_CACHE[(msg.chat.id, sent.message_id)] = (prompt[:60] or "Notes", out_text)
        if not is_last:
            time.sleep(0.25)

    for fn, content in code_files:
        _send_bytes(msg, fn, content.encode("utf-8"), f"📄 <code>{html.escape(fn)}</code>")
        time.sleep(0.2)


def _run_pdf(msg, topic: str, mode: str) -> None:
    uid = msg.from_user.id if msg.from_user else msg.chat.id
    ok, blk = store.check_access(uid, msg.chat.type, len(topic), (msg.from_user.username or "") if msg.from_user else "", (msg.from_user.first_name or "") if msg.from_user else "", mode=mode)
    if not ok:
        bot.reply_to(msg, blk)
        return
    wait = bot.reply_to(msg, "📄 <b>PDF ban rahi hai...</b>", parse_mode="HTML")
    stop_ev = threading.Event()
    threading.Thread(target=_keep_typing, args=(msg.chat.id, stop_ev), daemon=True).start()
    try:
        p = f"Write detailed, exam-ready notes/answers on: {topic}. Use clear headings and bullet points. Do not ask to login or run tools."
        if mode == MODE_MDAYUB:
            ans, badge = call_mdayub_ai(str(msg.chat.id), p, save_history=False)
            btag = f"{store.get_setting('bot_name')} · Created by {store.get_setting('owner_name')}"
        else:
            ans, badge = call_astra_gpt(str(msg.chat.id), p, save_user_msg=topic)
            btag = f"{HUB_BRAND} (Astra)"
        pdf_bytes = generate_pdf_bytes(topic[:65], ans, btag)
        store.record_usage(uid)
        fname = (re.sub(r"[^A-Za-z0-9_-]", "_", topic)[:36].strip("_") or "notes") + ".pdf"
        _send_bytes(msg, fname, pdf_bytes, f"📄 <b>{html.escape(topic[:80])}</b>\n<i>{html.escape(badge)}</i>")
        try:
            bot.delete_message(msg.chat.id, wait.message_id)
        except Exception:
            pass
    except Exception as e:
        bot.edit_message_text(f"⚠️ PDF error: {e}", msg.chat.id, wait.message_id)
    finally:
        stop_ev.set()


def _process_image(msg, file_id: str, mime: str, caption: str) -> None:
    uid = msg.from_user.id if msg.from_user else msg.chat.id
    sid = str(msg.chat.id)
    mode = store.get_mode(sid)
    if mode == MODE_TEMPMAIL:
        bot.reply_to(msg, "📧 Aap abhi <b>TempMail</b> mode me hain. Photo solve karne ke liye <b>🔄 Switch Bot</b> se Astra ya mdayub AI chunein!", parse_mode="HTML")
        return
    if not _check_force_sub(msg):
        return
    if not store.get_bool("allow_images") and not store.is_admin(uid):
        bot.reply_to(msg, "🚫 Image analysis abhi OFF hai.")
        return
    ok, blk = store.check_access(uid, msg.chat.type, len(caption), (msg.from_user.username or "") if msg.from_user else "", (msg.from_user.first_name or "") if msg.from_user else "", mode=mode)
    if not ok:
        bot.reply_to(msg, blk)
        return
    stop_ev = threading.Event()
    threading.Thread(target=_keep_typing, args=(msg.chat.id, stop_ev), daemon=True).start()
    try:
        img_bytes = bot.download_file(bot.get_file(file_id).file_path)
        ans, badge = analyze_image_unified(sid, mode, img_bytes, mime, caption)
        store.record_usage(uid)
        _deliver_ai_reply(msg, caption or "Image", ans, badge, mode)
    except Exception as e:
        bot.reply_to(msg, f"⚠️ {e}")
    finally:
        stop_ev.set()


@bot.message_handler(content_types=["photo"])
def handle_photo(msg):
    if msg.photo:
        _process_image(msg, msg.photo[-1].file_id, "image/jpeg", msg.caption or "")


@bot.message_handler(content_types=["document"])
def handle_doc(msg):
    doc = msg.document
    if not doc:
        return
    mime = (doc.mime_type or mimetypes.guess_type(doc.file_name or "")[0] or "").lower()
    if mime.startswith("image/"):
        _process_image(msg, doc.file_id, mime, msg.caption or "")


# ================= MAIN ROUTER (ALL 3 BOTS) =================
@bot.message_handler(content_types=["text"])
def handle_text(msg):
    text = (msg.text or "").strip()
    if not text or text.startswith("/"):
        return
    uid = msg.from_user.id if msg.from_user else msg.chat.id
    sid = str(msg.chat.id)
    mode = store.get_mode(sid)

    # Universal & Mode Buttons
    if text == BTN_SWITCH:
        cmd_switch(msg); return
    if text == BTN_USAGE:
        u = store.touch_user(uid, (msg.from_user.username or "") if msg.from_user else "", (msg.from_user.first_name or "") if msg.from_user else "")
        lim = store.effective_limit(u)
        lim_s = "∞ 👑" if store.is_admin(uid) else ("∞ ⭐" if lim == 0 else f"{lim}/day")
        bot.reply_to(msg, f"<b>📊 Usage</b>\n• Active Mode: <code>{html.escape(MODE_LABELS[mode])}</code>\n• Today: <b>{u['daily_msgs']}</b> / {lim_s}\n• Total Msgs: <b>{u['total_msgs']}</b> | TempMails: <b>{u['total_mails']}</b>", parse_mode="HTML")
        return
    if text == BTN_ABOUT:
        bot.reply_to(msg, f"<b>🚀 {html.escape(HUB_BRAND)}</b>\n• Active Mode: <code>{html.escape(MODE_LABELS[mode])}</code>\n• Owner: <b>{html.escape(store.get_setting('owner_name'))}</b>\n• Uptime: <code>{format_uptime()}</code>", parse_mode="HTML")
        return
    if text == BTN_ADMIN:
        cmd_admin(msg); return
    if text == BTN_POWER:
        if _require_admin(msg):
            ns = store.toggle_setting("bot_enabled")
            bot.reply_to(msg, f"⚡ <b>{html.escape(HUB_BRAND)}</b> ab <b>{'🟢 ON' if ns else '🔴 OFF'}</b> hai!", parse_mode="HTML")
        return
    if text == BTN_NEW_CHAT:
        cmd_reset(msg); return
    if text == BTN_MAKE_PDF:
        _toggle_pdf_mode(msg); return
    if text == BTN_MODEL:
        cmd_model(msg); return
    if text == BTN_SPEED:
        nxt = "fast" if store.get_groq_speed(sid) == "smart" else "smart"
        store.set_groq_speed(sid, nxt)
        bot.reply_to(msg, f"⚡ mdayub AI Speed: <b>{'Fast 🚀' if nxt == 'fast' else 'Smart 🧠'}</b>", parse_mode="HTML")
        return
    if text == BTN_CODE_FILES:
        cur = not store.get_code_files(sid)
        store.set_code_files(sid, cur)
        bot.reply_to(msg, f"📁 Auto code-to-file ab <b>{'ON' if cur else 'OFF'}</b> hai.", parse_mode="HTML")
        return

    # TempMail Buttons
    if text == BTN_NEW_MAIL:
        _create_user_mail(msg); return
    if text == BTN_INBOX:
        _check_user_inbox(msg.chat.id, uid, msg.message_id); return
    if text == BTN_MY_MAIL:
        mb = store.get_mailbox(uid)
        if not mb:
            bot.reply_to(msg, "Koi active email nahi hai. <b>📧 New Email</b> dabayein!", parse_mode="HTML")
        else:
            bot.reply_to(msg, f"📋 <b>Active Email:</b>\n<code>{html.escape(mb['address'])}</code>", parse_mode="HTML", reply_markup=_mail_inline_kb())
        return
    if text == BTN_DEL_MAIL:
        _stop_watcher(msg.chat.id)
        store.delete_mailbox(uid)
        bot.reply_to(msg, "🗑️ Active temp email delete ho gaya.")
        return

    # If in TempMail mode, guide user
    if mode == MODE_TEMPMAIL:
        bot.reply_to(msg, "📧 Aap <b>TempMail</b> mode me hain — neeche <b>📧 New Email</b> / <b>📥 Check Inbox</b> use karein, ya AI chat ke liye <b>🔄 Switch Bot</b> dabayein!", parse_mode="HTML")
        return

    # PDF Pending Mode
    if msg.chat.id in PENDING_PDF_CHATS:
        PENDING_PDF_CHATS.discard(msg.chat.id)
        if text.lower().strip(" .!?") in CANCEL_WORDS:
            bot.reply_to(msg, "✅ PDF Mode cancel ho gaya.")
            return
        _run_pdf(msg, text, mode)
        return

    if not _check_force_sub(msg):
        return

    ok, blk = store.check_access(uid, msg.chat.type, len(text), (msg.from_user.username or "") if msg.from_user else "", (msg.from_user.first_name or "") if msg.from_user else "", mode=mode)
    if not ok:
        bot.reply_to(msg, blk)
        return

    # Route to mdayub AI (White-Label Groq)
    if mode == MODE_MDAYUB:
        instant = check_instant_identity(text)
        if instant:
            store.record_usage(uid)
            _deliver_ai_reply(msg, text, instant, store.get_setting("model_label") or "mdayub-v1", MODE_MDAYUB)
            return
        stop_ev = threading.Event()
        threading.Thread(target=_keep_typing, args=(msg.chat.id, stop_ev), daemon=True).start()
        try:
            ans, badge = call_mdayub_ai(sid, text)
            store.record_usage(uid)
            _deliver_ai_reply(msg, text, ans, badge, MODE_MDAYUB)
        except Exception as e:
            bot.reply_to(msg, f"⚠️ {e}")
        finally:
            stop_ev.set()
        return

    # Route to Astra (OpenAI GPT-6)
    stop_ev = threading.Event()
    threading.Thread(target=_keep_typing, args=(msg.chat.id, stop_ev), daemon=True).start()
    try:
        ans, badge = call_astra_gpt(sid, text)
        store.record_usage(uid)
        _deliver_ai_reply(msg, text, ans, badge, MODE_ASTRA)
    except requests.HTTPError as e:
        r = getattr(e, "response", None)
        st_code = getattr(r, "status_code", "HTTP")
        hint = "\n💡 Tip: Admin Panel -> AI Identity & Dev -> Rotate Astra Device ID try karein (ya 🔄 Switch Bot se mdayub AI par shift ho jayein)." if st_code in (403, 429) else ""
        bot.reply_to(msg, f"⚠️ Astra error ({st_code}){hint}")
    except Exception as e:
        bot.reply_to(msg, f"⚠️ Astra error: {e}")
    finally:
        stop_ev.set()


def _notify_admins_boot() -> None:
    if not NOTIFY_ADMIN_ON_START:
        return
    gk = "Connected ✅" if get_groq_key() else "Not Set (/setgroq)"
    for aid in sorted(store.get_admins()):
        try:
            bot.send_message(
                aid,
                f"🚀 <b>{html.escape(HUB_BRAND)} Started!</b>\n"
                f"• Bots Inside: <code>Astra (GPT-6) + mdayub AI + TempMail</code>\n"
                f"• Power: <b>{'🟢 ON' if store.get_bool('bot_enabled') else '🔴 OFF'}</b> | Groq: <code>{gk}</code>\n"
                f"• Timer: <code>{f'{RUN_MINUTES} min' if RUN_MINUTES > 0 else 'Unlimited'}</code>",
                parse_mode="HTML",
                reply_markup=_dynamic_keyboard(aid, str(aid)),
            )
        except Exception:
            pass


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda s, f: _graceful_stop("Workflow/Server Signal"))
    if RUN_MINUTES > 0:
        threading.Thread(target=lambda: (time.sleep(RUN_MINUTES * 60), _graceful_stop(f"Auto-stop after {RUN_MINUTES} min")), daemon=True).start()
    print(f"[hub] {HUB_BRAND} ({BUILD})")
    start_health_server()
    _notify_admins_boot()
    bot.infinity_polling(timeout=60, long_polling_timeout=60)
