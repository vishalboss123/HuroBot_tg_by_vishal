#!/usr/bin/env python3
"""Standalone HuroBot access-management bot.

This manages access to the management bot only. It does NOT log in to Telegram
user accounts and never requests OTPs, 2FA passwords, phone numbers, or sessions.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
import urllib.error
import urllib.request
from pathlib import Path

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
OWNER_ID_RAW = os.environ.get("OWNER_ID", "").strip()
DB_PATH = Path(os.environ.get("MANAGEMENT_DB", "HuroBot_data/management/users.sqlite3"))
OWNER_URL = os.environ.get("OWNER_URL", "").strip()
SUPPORT_URL = os.environ.get("SUPPORT_URL", "").strip()
API_BASE = f"https://api.telegram.org/bot{BOT_TOKEN}"

if not BOT_TOKEN:
    raise SystemExit("Missing BOT_TOKEN environment variable.")
if not OWNER_ID_RAW.isdigit():
    raise SystemExit("Set OWNER_ID to your numeric Telegram user ID.")
OWNER_ID = int(OWNER_ID_RAW)
BOT_PHOTO_FILE_ID = None


def db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            state TEXT NOT NULL DEFAULT 'active',
            created_at INTEGER NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)
    conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES('secure_mode', 'off')")
    conn.commit()
    return conn


def api(method, payload=None):
    body = json.dumps(payload or {}).encode("utf-8")
    request = urllib.request.Request(
        f"{API_BASE}/{method}",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=40) as response:
        result = json.loads(response.read().decode("utf-8"))
    if not result.get("ok"):
        raise RuntimeError(result.get("description", "Telegram API request failed"))
    return result["result"]


def send(chat_id, text, reply_markup=None):
    payload = {"chat_id": chat_id, "text": text}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return api("sendMessage", payload)


def send_photo_or_text(chat_id, caption, reply_markup):
    if BOT_PHOTO_FILE_ID:
        try:
            return api("sendPhoto", {
                "chat_id": chat_id,
                "photo": BOT_PHOTO_FILE_ID,
                "caption": caption,
                "reply_markup": reply_markup,
            })
        except Exception as exc:
            print(f"Bot profile photo send failed; using text fallback: {type(exc).__name__}")
    return send(chat_id, caption, reply_markup)


def discover_bot_photo():
    """Use the bot's own current profile photo as the /start banner when available."""
    try:
        me = api("getMe")
        photos = api("getUserProfilePhotos", {"user_id": me["id"], "limit": 1})
        if photos.get("total_count") and photos.get("photos"):
            # Telegram returns photo sizes from smallest to largest.
            return photos["photos"][0][-1]["file_id"]
    except Exception as exc:
        print(f"Could not fetch bot profile photo: {type(exc).__name__}")
    return None


def is_owner(user_id):
    return user_id == OWNER_ID


def get_user(conn, user_id):
    return conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()


def secure_mode(conn):
    row = conn.execute("SELECT value FROM settings WHERE key='secure_mode'").fetchone()
    return row["value"] == "on"


def set_secure(conn, value):
    conn.execute(
        "INSERT INTO settings(key, value) VALUES('secure_mode', ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (value,),
    )
    conn.commit()


def home_keyboard():
    owner_button = {
        "text": "💖 OWNER",
        "style": "danger",
        "url": OWNER_URL or f"tg://user?id={OWNER_ID}",
    }
    support_button = (
        {"text": "💬 SUPPORT GROUP", "style": "danger", "url": SUPPORT_URL}
        if SUPPORT_URL else
        {"text": "💬 SUPPORT GROUP", "style": "danger", "callback_data": "support"}
    )
    return {
        "inline_keyboard": [
            [{"text": "🚀 LOGIN", "style": "primary", "callback_data": "login"}],
            [{"text": "📖 How To Use", "style": "success", "callback_data": "howto"}],
            [owner_button, support_button],
        ]
    }


def register_user(conn, user_id):
    user = get_user(conn, user_id)
    if user and user["state"] == "blocked":
        return False, "Access blocked. Contact the bot owner."
    if not user and secure_mode(conn):
        return False, "Registration is currently locked by the owner."
    conn.execute(
        "INSERT OR IGNORE INTO users(user_id, state, created_at) VALUES(?, 'active', ?)",
        (user_id, int(time.time())),
    )
    conn.commit()
    return True, None


def start_message(chat_id, user_id):
    conn = db()
    try:
        if is_owner(user_id):
            conn.execute(
                "INSERT OR IGNORE INTO users(user_id, state, created_at) VALUES(?, 'active', ?)",
                (user_id, int(time.time())),
            )
            conn.commit()
        else:
            ok, error = register_user(conn, user_id)
            if not ok:
                send(chat_id, error)
                return

        caption = (
            "🔥 HUROBOT MANAGEMENT 🔥\n\n"
            "⚡ Multi-Client Userbot Management Panel.\n"
            "Manage your access and view the available management options.\n\n"
            "Choose an option below to continue."
        )
        send_photo_or_text(chat_id, caption, home_keyboard())
    finally:
        conn.close()


def handle_callback(query):
    callback_id = query.get("id")
    sender = query.get("from") or {}
    user_id = sender.get("id")
    message = query.get("message") or {}
    chat_id = (message.get("chat") or {}).get("id")
    data = query.get("data", "")

    if callback_id:
        try:
            api("answerCallbackQuery", {"callback_query_id": callback_id})
        except Exception:
            pass
    if not user_id or not chat_id:
        return

    conn = db()
    try:
        user = get_user(conn, user_id)
        if data == "login":
            if is_owner(user_id):
                send(
                    chat_id,
                    "🔐 SECURE ACCOUNT CONNECTION\n\n"
                    "Owner access is active. To connect a Telegram user account, "
                    "use the official Telegram app or a trusted local HuroBot "
                    "installation on a device you control.\n\n"
                    "⚠️ Never send your phone number, login code (OTP), or "
                    "two-step verification password to this bot or another person.\n\n"
                    "This management bot does not receive credentials or store "
                    "Telegram user sessions. Use /status to check management access."
                )
            elif user and user["state"] == "active":
                send(
                    chat_id,
                    "🔐 SECURE ACCOUNT CONNECTION\n\n"
                    "Your HuroBot management access is active.\n\n"
                    "To connect a Telegram account, use the official Telegram "
                    "app or a trusted local HuroBot installation on a device "
                    "you control. Do not send your phone number, OTP, or 2FA "
                    "password in this bot chat.\n\n"
                    "This bot does not create or store Telegram user sessions."
                )
            else:
                ok, error = register_user(conn, user_id)
                send(chat_id, "✅ Management access activated. Tap 🚀 LOGIN again for secure connection instructions." if ok else error)
        elif data == "howto":
            send(
                chat_id,
                "📖 HOW TO USE\n\n"
                "/start — open the main menu\n"
                "/status — check management access\n"
                "/logout — remove your management registration\n"
                "/help — show this guide\n\n"
                "The bot never asks for your phone number, OTP, 2FA password, or Telegram session."
            )
        elif data == "support":
            send(chat_id, "Support group link is not configured yet. Ask the owner to set SUPPORT_URL.")
    finally:
        conn.close()


def handle_message(message):
    chat = message.get("chat") or {}
    sender = message.get("from") or {}
    chat_id = chat.get("id")
    user_id = sender.get("id")
    text = (message.get("text") or "").strip()
    if not chat_id or not user_id:
        return

    if text.startswith("/"):
        command = text.split()[0].split("@")[0].lower()
        args = text.split()[1:]
    else:
        return

    if command == "/start":
        start_message(chat_id, user_id)
        return

    conn = db()
    try:
        user = get_user(conn, user_id)
        owner = is_owner(user_id)

        if command in ("/help",):
            send(chat_id, "Use /start for the main menu.\n/status — access status\n/logout — remove your management registration.")
            return

        if command == "/status":
            if owner:
                send(chat_id, "Status: OWNER\nManagement access: active")
            elif user:
                send(chat_id, f"Management access: {user['state']}")
            else:
                send(chat_id, "Not registered. Send /start to request management-bot access.")
            return

        if command == "/logout":
            if owner:
                send(chat_id, "Owner registration cannot be removed here.")
            elif user:
                conn.execute("DELETE FROM users WHERE user_id=?", (user_id,))
                conn.commit()
                send(chat_id, "Your management-bot registration has been removed.")
            else:
                send(chat_id, "You do not have an active registration.")
            return

        if not owner:
            send(chat_id, "This command is owner-only.")
            return

        if command == "/users":
            rows = conn.execute(
                "SELECT user_id, state, created_at FROM users ORDER BY created_at DESC LIMIT 100"
            ).fetchall()
            lines = [f"{r['user_id']} — {r['state']}" for r in rows]
            send(chat_id, "Registered users (latest 100):\n" + ("\n".join(lines) if lines else "No registered users."))
            return

        if command in ("/block", "/unblock"):
            if len(args) != 1 or not args[0].isdigit():
                send(chat_id, f"Usage: {command} TELEGRAM_USER_ID")
                return
            target = int(args[0])
            if target == OWNER_ID:
                send(chat_id, "Owner cannot be blocked.")
                return
            state = "blocked" if command == "/block" else "active"
            if command == "/unblock":
                conn.execute(
                    "INSERT OR IGNORE INTO users(user_id, state, created_at) VALUES(?, 'active', ?)",
                    (target, int(time.time())),
                )
            conn.execute("UPDATE users SET state=? WHERE user_id=?", (state, target))
            conn.commit()
            send(chat_id, f"User {target}: {state}.")
            return

        if command == "/secure":
            if len(args) != 1 or args[0].lower() not in ("on", "off"):
                send(chat_id, "Usage: /secure on  OR  /secure off")
                return
            value = args[0].lower()
            set_secure(conn, value)
            send(chat_id, f"Secure registration mode: {value.upper()}\n" +
                 ("New registrations are locked." if value == "on" else "New registrations are open."))
            return

        send(chat_id, "Unknown command. Send /start.")
    finally:
        conn.close()


def main():
    global BOT_PHOTO_FILE_ID
    BOT_PHOTO_FILE_ID = discover_bot_photo()
    print("HuroBot Management Bot started (no user-account login/session handling).")
    offset = None
    while True:
        try:
            payload = {"timeout": 25, "allowed_updates": ["message", "callback_query"]}
            if offset is not None:
                payload["offset"] = offset
            updates = api("getUpdates", payload)
            for update in updates:
                offset = update["update_id"] + 1
                try:
                    if update.get("message"):
                        handle_message(update["message"])
                    elif update.get("callback_query"):
                        handle_callback(update["callback_query"])
                except Exception as exc:
                    print(f"Update handler error: {type(exc).__name__}: {exc}")
        except (urllib.error.URLError, TimeoutError, RuntimeError) as exc:
            print(f"Polling error: {type(exc).__name__}: {exc}")
            time.sleep(3)


if __name__ == "__main__":
    main()
