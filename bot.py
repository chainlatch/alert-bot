"""Chainlatch Alert Bot — price alerts delivered to Telegram.

Run:
    cp .env.example .env   # add BOT_TOKEN
    python bot.py
"""
from __future__ import annotations

import asyncio
import contextlib
import html
import logging
import time
from typing import Any

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import BotCommand, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from alert_bot.config import Settings
from alert_bot.db import AlertDB
from alert_bot.engine import evaluate_alerts, format_price, format_target
from alert_bot.prices import PriceError, fetch_prices, resolve_coin

logger = logging.getLogger("chainlatch.alert_bot")

HELP_TEXT = (
    "🔔 <b>Chainlatch Alert Bot</b>\n\n"
    "Set price alerts and get a message in this chat when the market moves.\n\n"
    "<b>Commands</b>\n"
    "/add &lt;coin&gt; &lt;above|below&gt; &lt;price&gt; — create an alert\n"
    "/list — show your active alerts\n"
    "/remove &lt;id&gt; — delete an alert\n\n"
    "<b>Examples</b>\n"
    "• /add btc above 100000\n"
    "• /add eth below 2500\n"
    "• /add solana above 180\n\n"
    "Tickers like BTC, ETH, SOL, BNB, XRP, DOGE and top coins work out of the box. "
    "For any other asset, use its CoinGecko id (e.g. /add render-token above 10).\n\n"
    "Alerts are checked every minute and repeat at most once per cooldown window. "
    "Not financial advice."
)


def _parse_target(raw: str) -> float:
    text = raw.strip().lower().replace("$", "").replace(",", "").replace("_", "")
    return float(text)


def _fmt_time(ts: int | None) -> str:
    if not ts:
        return "never"
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(int(ts)))


def build_router(settings: Settings, db: AlertDB) -> Router:
    router = Router(name="alerts")

    @router.message(CommandStart())
    async def cmd_start(message: Message) -> None:
        await message.answer(HELP_TEXT)

    @router.message(Command("help"))
    async def cmd_help(message: Message) -> None:
        await message.answer(HELP_TEXT)

    @router.message(Command("add"))
    async def cmd_add(message: Message, command: CommandObject) -> None:
        parts = (command.args or "").split()
        if len(parts) != 3:
            await message.reply("Usage: <code>/add &lt;coin&gt; &lt;above|below&gt; &lt;price&gt;</code>\nExample: <code>/add btc above 100000</code>")
            return
        coin_raw, direction, target_raw = parts
        direction = direction.lower()
        if direction not in {"above", "below"}:
            await message.reply("Direction must be <b>above</b> or <b>below</b>.")
            return
        try:
            target = _parse_target(target_raw)
            if target <= 0:
                raise ValueError
        except ValueError:
            await message.reply("Enter a valid positive price, e.g. <code>100000</code> or <code>0.25</code>.")
            return
        if db.count_for_chat(message.chat.id) >= settings.max_alerts_per_chat:
            await message.reply(f"You already have {settings.max_alerts_per_chat} alerts in this chat. Remove one with /remove &lt;id&gt; first.")
            return
        try:
            coin_id, symbol = resolve_coin(coin_raw)
        except ValueError:
            await message.reply("Tell me which coin to watch, e.g. <code>/add btc above 100000</code>.")
            return
        # Verify the coin exists and show the user the current price before saving.
        try:
            prices = await asyncio.to_thread(fetch_prices, [coin_id])
        except PriceError:
            prices = {}
        if coin_id not in prices:
            await message.reply(
                f"I couldn't find <b>{html.escape(coin_raw)}</b> on CoinGecko. "
                "Try a ticker like <code>btc</code> or a CoinGecko id like <code>render-token</code>."
            )
            return
        alert_id = db.add_alert(message.chat.id, coin_id, symbol, direction, target)
        if alert_id is None:
            await message.reply("You already have that exact alert.")
            return
        price = prices[coin_id]
        now_met = price >= target if direction == "above" else price <= target
        extra = "\n\nThis condition is already met, so it will trigger on the next check." if now_met else ""
        await message.reply(
            f"✅ Alert <b>#{alert_id}</b> created\n"
            f"<b>{symbol}</b> ({html.escape(coin_id)}) {direction} <b>{format_target(target)}</b>\n"
            f"Current price: <b>{format_price(price)}</b>{extra}\n\n"
            f"Checked every {settings.poll_interval}s. Re-alerts are muted for {settings.cooldown_minutes} min after a trigger. "
            "Use /list to manage alerts."
        )

    @router.message(Command("list"))
    async def cmd_list(message: Message) -> None:
        alerts = db.list_alerts(message.chat.id)
        if not alerts:
            await message.reply("You have no alerts yet. Create one with <code>/add btc above 100000</code>.")
            return
        lines = ["🔔 <b>Your alerts</b>"]
        for a in alerts:
            last = f"last fired {_fmt_time(a['last_triggered_at'])}" if a["last_triggered_at"] else "not fired yet"
            lines.append(
                f"<b>#{a['id']}</b> {html.escape(a['symbol'])} {a['direction']} <b>{format_target(a['target'])}</b> — {last}"
            )
        lines.append("\nRemove: <code>/remove &lt;id&gt;</code>")
        await message.answer("\n".join(lines))

    @router.message(Command("remove"))
    async def cmd_remove(message: Message, command: CommandObject) -> None:
        raw = (command.args or "").strip().lstrip("#")
        if not raw.isdigit():
            await message.reply("Usage: <code>/remove &lt;id&gt;</code> — see /list for ids.")
            return
        if db.remove_alert(message.chat.id, int(raw)):
            await message.reply(f"🗑 Alert #{raw} removed.")
        else:
            await message.reply(f"I couldn't find alert #{raw} in this chat. Use /list to see your alerts.")

    @router.callback_query(F.data.startswith("del:"))
    async def on_remove_button(callback: CallbackQuery) -> None:
        if not callback.data or not callback.message:
            return
        raw = callback.data.split(":", 1)[1]
        if raw.isdigit() and db.remove_alert(callback.message.chat.id, int(raw)):
            with contextlib.suppress(TelegramAPIError):
                await callback.message.edit_reply_markup(reply_markup=None)
            await callback.answer("Alert removed")
        else:
            await callback.answer("This alert was already removed", show_alert=False)

    return router


def _trigger_text(trigger: Any, settings: Settings) -> str:
    arrow = "▲" if trigger.direction == "above" else "▼"
    return (
        f"🔔 <b>{html.escape(trigger.symbol)} price alert</b> {arrow}\n"
        f"<b>{html.escape(trigger.coin_id)}</b> is now {trigger.direction} <b>{format_target(trigger.target)}</b>.\n\n"
        f"Current price: <b>{format_price(trigger.price)}</b>\n"
        f"Alert #{trigger.alert_id} • checked every {settings.poll_interval}s\n\n"
        "<i>Not financial advice.</i>"
    )


async def check_alerts_once(bot: Bot, db: AlertDB, settings: Settings) -> int:
    """Fetch prices, fire due alerts, return the number of alerts triggered."""
    alerts = db.all_alerts()
    if not alerts:
        return 0
    coin_ids = sorted({a["coin_id"] for a in alerts})
    try:
        prices = await asyncio.to_thread(fetch_prices, coin_ids)
    except PriceError as exc:
        logger.warning("Price check failed: %s", exc)
        return 0
    now = int(time.time())
    triggers = evaluate_alerts(alerts, prices, now=now, cooldown_seconds=settings.cooldown_minutes * 60)
    sent = 0
    for trigger in triggers:
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔕 Remove this alert", callback_data=f"del:{trigger.alert_id}")]])
        try:
            await bot.send_message(trigger.chat_id, _trigger_text(trigger, settings), reply_markup=kb)
        except TelegramAPIError as exc:
            logger.warning("Could not deliver alert #%s to chat %s: %s", trigger.alert_id, trigger.chat_id, exc)
            continue
        db.mark_triggered(trigger.alert_id, now=now)
        sent += 1
    return sent


async def alert_loop(bot: Bot, db: AlertDB, settings: Settings) -> None:
    logger.info("Alert loop started (every %ss)", settings.poll_interval)
    while True:
        try:
            await check_alerts_once(bot, db, settings)
        except asyncio.CancelledError:
            raise
        except Exception:  # keep the loop alive on unexpected errors
            logger.exception("Unexpected error in alert loop")
        await asyncio.sleep(settings.poll_interval)


def build_dispatcher(settings: Settings, db: AlertDB) -> Dispatcher:
    dp = Dispatcher()
    dp.include_router(build_router(settings, db))
    return dp


async def _set_commands(bot: Bot) -> None:
    with contextlib.suppress(TelegramAPIError):
        await bot.set_my_commands(
            [
                BotCommand(command="start", description="How price alerts work"),
                BotCommand(command="add", description="Add a price alert"),
                BotCommand(command="list", description="List active alerts"),
                BotCommand(command="remove", description="Remove an alert by id"),
                BotCommand(command="help", description="Help"),
            ]
        )


async def main() -> None:
    from dotenv import load_dotenv

    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = Settings.from_env()
    db = AlertDB(settings.db_path)
    bot = Bot(token=settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True))
    dp = build_dispatcher(settings, db)
    await _set_commands(bot)
    me = await bot.get_me()
    logger.info("Alert bot @%s started", me.username)
    loop_task = asyncio.create_task(alert_loop(bot, db, settings))
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        loop_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await loop_task
        await bot.session.close()
        db.close()


if __name__ == "__main__":
    asyncio.run(main())
