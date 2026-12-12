"""Send every due, not-yet-sent message from messages.json to a Telegram channel.

A message is due once its scheduled time has passed, as long as it is no more
than MAX_LATE_HOURS late (default 36). Nothing is sent during quiet hours
(QUIET_START..QUIET_END local time in TIMEZONE, default 22-7 America/Toronto);
a message that comes due then waits until morning. Sent messages are recorded (by their "datetime"
string) in sent.json, so late or repeated workflow runs never send twice.
"""

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

SENT_PATH = "sent.json"


def load_json(path: str, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save_sent(sent: list[str]) -> None:
    with open(SENT_PATH, "w", encoding="utf-8") as f:
        json.dump(sent, f, indent=2)
        f.write("\n")


class TelegramError(RuntimeError):
    pass


def _post(token: str, chat_id, text: str) -> dict:
    """Call sendMessage and return Telegram's JSON reply, also for HTTP errors."""
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=json.dumps({"chat_id": chat_id, "text": text}).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        # Telegram explains every 4xx in the JSON body ("description").
        try:
            return json.load(e)
        except (ValueError, OSError):
            return {"ok": False, "error_code": e.code, "description": e.reason}


def send_message(token: str, chat_id, text: str):
    """Send text; return the chat's new id if Telegram says the group moved."""
    reply = _post(token, chat_id, text)
    if reply.get("ok"):
        return None
    # A group becomes a "supergroup" (with a new id) when some settings change,
    # e.g. topics or visible history. Telegram then refuses the old id with a
    # 400 and names the new one, so retry there.
    new_id = (reply.get("parameters") or {}).get("migrate_to_chat_id")
    if new_id:
        reply = _post(token, new_id, text)
        if reply.get("ok"):
            return new_id
    raise TelegramError(
        f"Telegram error {reply.get('error_code')}: {reply.get('description')}"
    )


def main() -> int:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    channel_id = os.environ.get("TELEGRAM_CHANNEL_ID")
    if not token or not channel_id:
        print("ERROR: TELEGRAM_BOT_TOKEN and TELEGRAM_CHANNEL_ID must be set.", file=sys.stderr)
        return 1

    try:
        env_json = os.environ.get("MESSAGES_JSON")
        messages = json.loads(env_json) if env_json else load_json("messages.json", None)
        if messages is None:
            raise FileNotFoundError("messages.json")
        sent = load_json(SENT_PATH, [])
        max_late = timedelta(hours=float(os.environ.get("MAX_LATE_HOURS") or 36))
        tz = ZoneInfo(os.environ.get("TIMEZONE") or "America/Toronto")
        quiet_start = int(os.environ.get("QUIET_START") or 22)
        quiet_end = int(os.environ.get("QUIET_END") or 7)
    except (FileNotFoundError, json.JSONDecodeError, ValueError, KeyError) as e:
        print(f"ERROR: Could not load configuration: {e}", file=sys.stderr)
        return 1

    now = datetime.now(timezone.utc)
    local_hour = now.astimezone(tz).hour
    if quiet_start > quiet_end:
        quiet = local_hour >= quiet_start or local_hour < quiet_end
    else:
        quiet = quiet_start <= local_hour < quiet_end
    if quiet:
        print(f"Quiet hours in {tz} (local hour {local_hour}); not sending now.")
        return 0

    sent_set = set(sent)
    newly_sent = 0
    exit_code = 0

    for entry in messages:
        key = entry.get("datetime")
        if key in sent_set:
            continue
        try:
            scheduled = datetime.fromisoformat(key)
            if scheduled.tzinfo is None:
                raise ValueError("missing timezone offset")
        except (TypeError, ValueError) as e:
            print(f"WARNING: Skipping invalid entry ({e}): {entry}", file=sys.stderr)
            continue

        lateness = now - scheduled
        if lateness < timedelta(0):
            continue  # not due yet
        if lateness > max_late:
            continue  # too old; never send stale messages

        try:
            new_id = send_message(token, channel_id, entry["message"])
        except (urllib.error.URLError, RuntimeError, KeyError) as e:
            print(f"ERROR: Failed to send message scheduled at {key}: {e}", file=sys.stderr)
            exit_code = 1
            break
        if new_id:
            channel_id = new_id
            print(
                "NOTE: The Telegram group was upgraded to a supergroup and has a new id. "
                "Sent there instead. Updating the TELEGRAM_CHANNEL_ID secret to the new "
                "id (it starts with -100) saves this extra step.",
                file=sys.stderr,
            )

        print(f"SENT [{key}] ({int(lateness.total_seconds() // 60)} min late) {entry['message'][:40]!r}")
        sent.append(key)
        sent_set.add(key)
        newly_sent += 1

    if newly_sent:
        save_sent(sent)
    else:
        print(f"Nothing due at {now:%Y-%m-%dT%H:%M:%SZ}.")

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
