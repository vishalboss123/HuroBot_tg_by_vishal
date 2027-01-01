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
import urllib.parse
import urllib.request
from pathlib import Path

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
OWNER_ID_RAW = os.environ.get("OWNER_ID", "").strip()
DB_PATH = Path(os.environ.get("MANAGEMENT_DB", "HuroBot_data/management/users.sqlite3"))
API_BASE = f"https://api.telegram.org/bot{BOT_TOKEN}"

if not BOT_TOKEN:
    raise SystemExit("Missing BOT_TOKEN environment variable.")
if not OWNER_ID_RAW.isdigit():
    raise SystemExit("Set OWNER_ID to your numeric Telegram user ID.")
OWNER_ID = int(OWNER_ID_RAW)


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
    conn.execute(
        "INSERT OR IGNORE INTO settings(key, value) VALUES('secure_mode', 'off')"
    )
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


def send(chat_id, text):
    api("sendMessage", {"chat_id": chat_id, "text": text})


def is_owner(user_id):
    return user_id == OWNER_ID


def get_user(conn, user_id):
    return conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()


def secure_mode(conn):
    row = conn.execute(
        "SELECT value FROM settings WHERE key='secure_mode'"
    ).fetchone()
    return row["value"] == "on"


def set_secure(conn, value):
    conn.execute(
        "INSERT INTO settings(key, value) VALUES('secure_mode', ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (value,),
    )
    conn.commit()


def handle(message):
    chat = message.get("chat") or {}
    sender = message.get("from") or {}
    chat_id = chat.get("id")
    user_id = sender.get("id")
    text = (message.get("text") or "").strip()
    if not chat_id or not user_id or not text.startswith("/"):
        return

    command = text.split()[0].split("@")[0].lower()
    args = text.split()[1:]
    conn = db()
    try:
        user = get_user(conn, user_id)
        owner = is_owner(user_id)

        if command in ("/start", "/help"):
            if owner:
                conn.execute(
                    "INSERT OR IGNORE INTO users(user_id, state, created_at) VALUES(?, 'active', ?)",
                    (user_id, int(time.time())),
                )
                conn.commit()
                send(chat_id, "HuroBot Management\nOwner access active.\n\n/status — access status\n/users — registered users\n/block ID — block a user\n/unblock ID — unblock a user\n/secure on|off — control new registrations\n/logout — remove your registration")
                return
            if user and user["state"] == "blocked":
                send(chat_id, "Access blocked. Contact the bot owner.")
                return
            if not user and secure_mode(conn):
                send(chat_id, "Registration is currently locked by the owner.")
                return
            conn.execute(
                "INSERT OR IGNORE INTO users(user_id, state, created_at) VALUES(?, 'active', ?)",
                (user_id, int(time.time())),
            )
            conn.commit()
            send(chat_id, "Welcome to HuroBot Management. Your management-bot access is registered.\n\n/status — view your access status\n/logout — remove your registration\n/help — show help\n\nThis bot does not connect to Telegram user accounts or create user sessions.")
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
            if not rows:
                send(chat_id, "No registered users.")
            else:
                lines = [f"{r['user_id']} — {r['state']}" for r in rows]
                send(chat_id, "Registered users (latest 100):\n" + "\n".join(lines))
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

        send(chat_id, "Unknown command. Send /help.")
    finally:
        conn.close()


def main():
    print("HuroBot Management Bot started (no user-account login/session handling).")
    offset = None
    while True:
        try:
            payload = {"timeout": 25, "allowed_updates": ["message"]}
            if offset is not None:
                payload["offset"] = offset
            updates = api("getUpdates", payload)
            for update in updates:
                offset = update["update_id"] + 1
                message = update.get("message")
                if message:
                    try:
                        handle(message)
                    except Exception as exc:
                        print(f"Update handler error: {type(exc).__name__}: {exc}")
        except (urllib.error.URLError, TimeoutError, RuntimeError) as exc:
            print(f"Polling error: {type(exc).__name__}: {exc}")
            time.sleep(3)


if __name__ == "__main__":
    main()
