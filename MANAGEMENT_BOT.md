# HuroBot Management Bot (standalone)

This is an **add-on**, kept separate from the existing HuroBot userbot. It uses
the Telegram Bot API and Python's standard library; it does not replace or
modify existing HuroBot commands.

## What it does

- `/start` and `/help`: register a user for this management bot.
- `/status`: show the user's management-bot access state.
- `/logout`: remove the user's management-bot registration.
- Owner-only `/users`, `/block ID`, `/unblock ID`.
- Owner-only `/secure on|off`: lock or open new registrations.

The database stores only the Telegram numeric user ID, access state, and
registration timestamp. It does **not** request or store phone numbers, OTPs,
2FA passwords, Telegram user-session files, or API credentials. This is
management-bot registration, not Telegram user-account login or Telethon
session creation.

## Run separately

Python 3.10+ is recommended. Set these environment variables in your hosting
provider's secret/config settings (never commit real values):

- `BOT_TOKEN`: token created with BotFather.
- `OWNER_ID`: your numeric Telegram user ID.
- Optional `MANAGEMENT_DB`: database path (default:
  `HuroBot_data/management/users.sqlite3`).

Then run:

```bash
python management_bot.py
```

Run this process separately from `python hurobot.py`. No existing source file
or dependency file needs to be edited. Use a private deployment and restrict
access to the bot token.


## Welcome screen customization

On `/start`, the bot attempts to fetch its own current Telegram profile photo
and uses it as the welcome banner. If no profile photo is set or Telegram
cannot return it, the bot sends the same welcome text and buttons without a
photo.

Optional environment variables:

- `OWNER_URL`: public Telegram profile/group URL for the OWNER button. If
  omitted, it uses a Telegram user link based on `OWNER_ID`.
- `SUPPORT_URL`: support group URL. If omitted, the button explains that the
  support URL has not been configured.

The inline buttons use Telegram's `primary` (blue), `success` (green), and
`danger` (red) button styles where supported by the user's Telegram client.
