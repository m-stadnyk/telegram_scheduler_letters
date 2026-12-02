# Telegram Channel Scheduler Bot

This repository automatically sends pre-written messages to a Telegram channel at scheduled times. You populate a `messages.json` file with your message text and the exact datetime you want each one sent, then GitHub Actions runs a check on your chosen schedule and delivers every message whose time has passed and that hasn't been sent yet. Sent messages are recorded in `sent.json`.

The main branch intentionally has no cron schedule and will not send anything. All active scheduling lives on dedicated implementation branches, each backed by its own GitHub environment with isolated secrets.

---

## Overview

Each deployment follows this structure:

- A branch named `implementation/[name]` holds your messages and workflow config
- A GitHub environment named to match sits at the repository level and stores the credentials
- The workflow on that branch references the environment and runs on your chosen cron schedule

This keeps multiple independent schedules (different bots, channels, or campaigns) cleanly separated without any shared state.

---

## Prerequisites

- A GitHub account with this repository forked to your own account
- A Telegram account
- A Telegram channel where you are an administrator

---

## Step 1 — Create a Telegram Bot

1. Open Telegram and search for **@BotFather**.
2. Send the command `/newbot`.
3. Follow the prompts: choose a display name and a username (the username must end in `bot`, e.g. `my_scheduler_bot`).
4. BotFather will reply with a **token** that looks like `123456789:ABCDefGhIJKlmNoPQRstuVWXyz`. Copy it — you will need it in Step 3.

---

## Step 2 — Add the Bot to Your Channel and Get the Channel ID

1. Go to your Telegram channel settings and add your new bot as an **administrator** with permission to post messages.
2. To find the channel ID:
   - **Public channels**: The channel ID is its username prefixed with `@`, e.g. `@mychannel`. Alternatively, forward any message from the channel to [@username_to_id_bot](https://t.me/username_to_id_bot) to get the numeric ID. Public channel numeric IDs start with `-100`, e.g. `-1001234567890`.
   - **Private channels**: Forward a message from the channel to [@username_to_id_bot](https://t.me/username_to_id_bot). The numeric ID shown (starting with `-100`) is the one to use.
3. Use either `@channelusername` or the full numeric ID (e.g. `-1001234567890`) as your channel ID.

> **Note on the `-100` prefix:** Telegram supergroups and channels have IDs that begin with `-100` when represented numerically. If a tool shows you a shorter number without this prefix, prepend `-100` to form the full ID.

---

## Step 3 — Create an Implementation Branch

Create a new branch from main using the naming convention `implementation/[name]`, where `[name]` describes this particular deployment (e.g. `implementation/product-launch` or `implementation/weekly-digest`):

```bash
git checkout -b implementation/my-campaign
git push -u origin implementation/my-campaign
```

All further changes in this guide are made on this branch.

---

## Step 4 — Create a Matching GitHub Environment

1. In your GitHub repository, go to **Settings → Environments**.
2. Click **New environment** and give it the same name you used for the branch suffix, e.g. `my-campaign`.
3. Inside the environment, click **Add secret** and add the following two secrets:

| Secret name            | Value                                      |
|------------------------|--------------------------------------------|
| `TELEGRAM_BOT_TOKEN`   | The token from BotFather (Step 1)          |
| `TELEGRAM_CHANNEL_ID`  | Your channel's username or numeric ID (Step 2) |

These values are scoped to this environment only and will never appear in logs.

---

## Step 5 — Update the Workflow Config

On your implementation branch, open `.github/workflows/scheduler.yml` and make two changes:

**1. Set the environment name** to match what you created in Step 4:

```yaml
jobs:
  send:
    runs-on: ubuntu-latest
    environment: my-campaign   # ← your environment name here
```

**2. Add a cron schedule.** Run it shortly after your messages are due, a few times over, because GitHub often starts scheduled runs late or skips them. The example below runs hourly at minute 7 from 15:07 to 20:07 UTC:

```yaml
on:
  schedule:
    - cron: '7 15-20 * * *'   # ← your schedule here
```

**3. (Optional) Set `MAX_LATE_HOURS`** as a variable on your GitHub environment (Settings → Environments → your environment → Variables). A message more than this many hours late is skipped instead of sent. Defaults to `12`.

Commit and push this change to your implementation branch.

---

## Step 6 — Populate `messages.json`

Edit `messages.json` on your implementation branch. Each entry needs two fields datetime and message:

```json
[
  {
    "datetime": "2026-06-01T09:00:00+03:00",
    "message": "Your message text here."
  },
  {
    "datetime": "2026-06-05T18:00:00+00:00",
    "message": "Another message, scheduled in UTC this time."
  }
]
```

- **`datetime`** — ISO 8601 format with a timezone offset. See the section below for details.
- **`message`** — Plain text. No HTML, no Markdown.

Commit and push the file to your implementation branch. The scheduler will start picking up entries automatically once the workflow runs.

---

## Timezone Handling

Every `datetime` value **must** include a timezone offset such as `+03:00` or `-05:00` or `+00:00`. The bot converts all times to UTC internally before comparing them to the current time, so you can freely mix offsets across entries.

If you omit the offset, the entry will be skipped with a warning.

---

## Testing Manually with `workflow_dispatch`

You can trigger the workflow at any time without waiting for the cron schedule:

1. Go to the **Actions** tab in your repository.
2. Select **Send Scheduled Messages** from the left sidebar.
3. Use the branch selector to pick your implementation branch.
4. Click **Run workflow → Run workflow**.

This is useful for verifying that your environment secrets are configured correctly. To send a test message, add an entry to `messages.json` with a datetime a minute or two in the past, commit it, then run the workflow.

---

## How Delivery Works

Each run sends every message that is:

1. **due** — its `datetime` has passed,
2. **not too old** — no more than `MAX_LATE_HOURS` (default 12) late, and
3. **not already sent** — its `datetime` is not listed in `sent.json`.

After sending, the workflow commits the updated `sent.json` back to the branch ("Record sent messages"). Because of this, late or repeated runs are harmless: a message is sent at most once. Pull before pushing your own edits, since the workflow may have committed in the meantime.

Each message's `datetime` is its ID in `sent.json`, so give every message a unique `datetime`. To resend a message, remove its line from `sent.json`.

---

## Limitations

- **Delivery time is not exact.** GitHub can start scheduled runs an hour or more late, or skip them. A message arrives at the first run after it is due, not at the exact minute.
- **Retries depend on the schedule.** If Telegram is unreachable, the message is retried on the next scheduled run, as long as it is still within `MAX_LATE_HOURS`.
- **Plain text only.** The bot uses Telegram's default parse mode, so special characters are sent as-is and no formatting is applied.
