# Chainlatch Alert Bot

Telegram price alerts for crypto communities and traders. Users create alerts with a single command; the bot checks CoinGecko every minute and posts a clean alert when the condition is met.

**Live demo:** [@ChainlatchAlertDemoBot](https://t.me/ChainlatchAlertDemoBot) — try `/add eth above 1500`, then `/list`.

## Features

- `/add <coin> <above|below> <price>` — e.g. `/add btc above 100000`, `/add eth below 2500`, `/add render-token above 10`.
- `/list` — active alerts with ids and last-triggered timestamps.
- `/remove <id>` — delete an alert; triggered alerts also carry a one-tap **Remove this alert** button.
- **Symbol aliases** for 25+ top coins + any CoinGecko id; unknown ids are validated against live prices before saving.
- **Cooldown** — an alert does not re-fire for `COOLDOWN_MINUTES` after a trigger (default 6h).
- **SQLite** persistence; no external services besides CoinGecko's free public API.

## Setup

```powershell
Copy-Item .env.example .env   # add BOT_TOKEN from @BotFather
python -m pip install -r requirements.txt
python bot.py
```

Works in private chats, groups and channels (add the bot to the chat; commands can be sent by chat admins).

## Environment variables

`BOT_TOKEN` (required), `DB_PATH` (`alert_bot.sqlite3`), `POLL_INTERVAL` (60s, min 15), `COOLDOWN_MINUTES` (360), `MAX_ALERTS_PER_CHAT` (20).

## How it works

1. Command handlers validate input and store alerts in SQLite.
2. A background loop fetches prices for all tracked coin ids in one CoinGecko `/simple/price` request, evaluates conditions, and sends triggers via aiogram with a remove button.
3. Each trigger updates `last_triggered_at` and `trigger_count`; cooldown logic prevents spam.
4. Network failures are logged and the loop keeps running.

## Tests

```powershell
python -m pytest -q
```

Tests cover alert CRUD and validation, duplicate handling, cooldown/direction logic, missing prices, price formatting, symbol resolution and mocked HTTP responses.

## Extension ideas (quoted as custom work)

- DEX pair / new-listing alerts via DexScreener
- Whale wallet or token-transfer alerts via public RPC/explorers
- Alerts into a specific Telegram topic or multiple chats
- Custom chart snapshot in the alert message
