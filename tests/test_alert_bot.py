from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from alert_bot.config import Settings  # noqa: E402
from alert_bot.db import AlertDB  # noqa: E402
from alert_bot.engine import evaluate_alerts, format_price, format_target  # noqa: E402
from alert_bot.prices import PriceError, fetch_prices, resolve_coin  # noqa: E402


@pytest.fixture()
def db():
    database = AlertDB(":memory:")
    yield database
    database.close()


def test_settings_from_env():
    s = Settings.from_env({"BOT_TOKEN": "1:x", "POLL_INTERVAL": "5", "COOLDOWN_MINUTES": "15"})
    assert s.poll_interval == 15  # clamped
    assert s.cooldown_minutes == 15
    assert s.max_alerts_per_chat == 20
    with pytest.raises(ValueError):
        Settings.from_env({})


def test_resolve_coin_aliases_and_ids():
    assert resolve_coin("BTC") == ("bitcoin", "BTC")
    assert resolve_coin(" eth ") == ("ethereum", "ETH")
    assert resolve_coin("render-token") == ("render-token", "TOKEN")
    assert resolve_coin("bitcoin cash") == ("bitcoin-cash", "CASH")
    with pytest.raises(ValueError):
        resolve_coin("  ")


def test_db_alert_lifecycle(db):
    a1 = db.add_alert(10, "bitcoin", "BTC", "above", 100000, now=1000)
    assert a1 == 1
    assert db.add_alert(10, "bitcoin", "BTC", "above", 100000) is None  # duplicate
    assert db.add_alert(20, "bitcoin", "BTC", "above", 100000) == 2  # other chat is fine
    a3 = db.add_alert(10, "ethereum", "ETH", "below", 2500, now=1001)
    assert db.count_for_chat(10) == 2
    assert [a["id"] for a in db.list_alerts(10)] == [a1, a3]
    assert db.active_coin_ids() == ["bitcoin", "ethereum"]
    assert db.remove_alert(20, a1) is False  # wrong chat
    assert db.remove_alert(10, a1) is True
    assert db.get_alert(a1) is None
    db.mark_triggered(a3, now=5000)
    assert db.get_alert(a3)["last_triggered_at"] == 5000
    assert db.get_alert(a3)["trigger_count"] == 1
    with pytest.raises(ValueError):
        db.add_alert(10, "bitcoin", "BTC", "sideways", 1)
    with pytest.raises(ValueError):
        db.add_alert(10, "bitcoin", "BTC", "above", -1)


def test_evaluate_alerts_respects_direction_cooldown_and_missing_prices():
    alerts = [
        {"id": 1, "chat_id": 10, "coin_id": "bitcoin", "symbol": "BTC", "direction": "above", "target": 100000, "last_triggered_at": None},
        {"id": 2, "chat_id": 10, "coin_id": "ethereum", "symbol": "ETH", "direction": "below", "target": 2500, "last_triggered_at": None},
        {"id": 3, "chat_id": 10, "coin_id": "solana", "symbol": "SOL", "direction": "above", "target": 200, "last_triggered_at": None},
        {"id": 4, "chat_id": 10, "coin_id": "bitcoin", "symbol": "BTC", "direction": "above", "target": 90000, "last_triggered_at": 9950},
    ]
    prices = {"bitcoin": 101_250.0, "ethereum": 2_400.0, "solana": 150.0}
    triggered = evaluate_alerts(alerts, prices, now=10000, cooldown_seconds=3600)
    assert [t.alert_id for t in triggered] == [1, 2]  # #3 not hit; #4 in cooldown
    # After the cooldown, #4 fires again
    triggered_later = evaluate_alerts(alerts, prices, now=14000, cooldown_seconds=3600)
    assert [t.alert_id for t in triggered_later] == [1, 2, 4]
    assert triggered[0].price == 101_250.0 and triggered[1].direction == "below"


def test_format_helpers():
    assert format_price(101_250) == "$101,250.00"
    assert format_price(2.5) == "$2.5"
    assert format_price(0.123456) == "$0.1235"
    assert format_price(0.000123) == "$0.000123"
    assert format_target(100000) == "$100,000.00"
    assert format_target(2.5) == "$2.5"
    assert format_target(0.000123) == "$0.000123"


def test_fetch_prices_parses_and_validates():
    class Resp:
        status_code = 200
        def raise_for_status(self):
            return None
        def json(self):
            return {"bitcoin": {"usd": 50000.0, "last_updated_at": 1}, "bad": {"usd": None}}

    class Session:
        def get(self, *a, **k):
            return Resp()

    prices = fetch_prices(["bitcoin", "bad", "missing"], session=Session())
    assert prices == {"bitcoin": 50000.0}
    assert fetch_prices([]) == {}

    class Broken:
        def get(self, *a, **k):
            raise OSError("offline")

    with pytest.raises(PriceError):
        fetch_prices(["bitcoin"], session=Broken())
