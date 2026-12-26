"""Pure alert evaluation helpers (testable without Telegram or network)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable


@dataclass(frozen=True)
class Trigger:
    alert_id: int
    chat_id: int
    coin_id: str
    symbol: str
    direction: str
    target: float
    price: float
    alert: dict[str, Any]


def evaluate_alerts(alerts: Iterable[dict[str, Any]], prices: dict[str, float], *, now: int, cooldown_seconds: int) -> list[Trigger]:
    """Return alerts whose condition is met and whose cooldown has elapsed."""
    triggers: list[Trigger] = []
    for alert in alerts:
        coin_id = str(alert.get("coin_id") or "").lower()
        price = prices.get(coin_id)
        if price is None:
            continue
        last = alert.get("last_triggered_at")
        if last is not None and (now - int(last)) < cooldown_seconds:
            continue
        target = float(alert["target"])
        direction = str(alert["direction"]).lower()
        hit = (direction == "above" and price >= target) or (direction == "below" and price <= target)
        if hit:
            triggers.append(
                Trigger(
                    alert_id=int(alert["id"]),
                    chat_id=int(alert["chat_id"]),
                    coin_id=coin_id,
                    symbol=str(alert.get("symbol") or coin_id.upper()),
                    direction=direction,
                    target=target,
                    price=float(price),
                    alert=dict(alert),
                )
            )
    return triggers


def format_price(price: float) -> str:
    """Human-friendly USD formatting across very different price scales."""
    value = float(price)
    if value >= 1000:
        return f"${value:,.2f}"
    if value >= 1:
        return f"${value:,.4f}".rstrip("0").rstrip(".")
    if value >= 0.01:
        return f"${value:.4f}"
    return f"${value:.6f}"


def format_target(price: float) -> str:
    value = float(price)
    if value >= 1:
        return f"${value:,.2f}".rstrip("0").rstrip(".") if value < 1000 else f"${value:,.2f}"
    return f"${value:.6f}".rstrip("0").rstrip(".")
