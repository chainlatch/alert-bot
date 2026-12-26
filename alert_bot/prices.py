"""Price fetching and CoinGecko coin lookup."""
from __future__ import annotations

from typing import Any

import requests

SIMPLE_PRICE_URL = "https://api.coingecko.com/api/v3/simple/price"
COINS_LIST_URL = "https://api.coingecko.com/api/v3/coins/list"

# Common tickers → CoinGecko IDs. Full CoinGecko IDs are always accepted too (e.g. "render-token").
SYMBOL_TO_ID: dict[str, str] = {
    "btc": "bitcoin",
    "eth": "ethereum",
    "sol": "solana",
    "bnb": "binancecoin",
    "xrp": "ripple",
    "doge": "dogecoin",
    "ada": "cardano",
    "avax": "avalanche-2",
    "link": "chainlink",
    "dot": "polkadot",
    "matic": "matic-network",
    "pol": "polygon-ecosystem-token",
    "ltc": "litecoin",
    "ton": "the-open-network",
    "trx": "tron",
    "shib": "shiba-inu",
    "uni": "uniswap",
    "atom": "cosmos",
    "near": "near",
    "apt": "aptos",
    "arb": "arbitrum",
    "op": "optimism",
    "sui": "sui",
    "pepe": "pepe",
    "wif": "dogwifcoin",
    "bonk": "bonk",
}


class PriceError(RuntimeError):
    pass


def resolve_coin(token: str) -> tuple[str, str]:
    """Resolve a ticker (BTC), a CoinGecko id (bitcoin) or a spaced name (bitcoin cash) to (coin_id, symbol).

    Known tickers are mapped locally. Anything else is treated as a CoinGecko id: the bot verifies
    the id against the live prices response before saving an alert.
    """
    raw = " ".join((token or "").strip().lower().split())
    if not raw:
        raise ValueError("Coin is required")
    if raw in SYMBOL_TO_ID:
        coin_id = SYMBOL_TO_ID[raw]
        return coin_id, raw.upper()
    coin_id = "-".join(raw.split())
    guess_symbol = raw.replace("-", " ").split()[-1].upper()
    return coin_id, guess_symbol


def fetch_prices(coin_ids: list[str], *, session: requests.Session | None = None, timeout: float = 15.0) -> dict[str, float]:
    """Fetch USD prices for CoinGecko ids. Returns {coin_id: price}; raises PriceError on failure."""
    ids = sorted({c.strip().lower() for c in coin_ids if c and c.strip()})
    if not ids:
        return {}
    session = session or requests.Session()
    try:
        response = session.get(
            SIMPLE_PRICE_URL,
            params={"ids": ",".join(ids), "vs_currencies": "usd", "include_last_updated_at": "true"},
            timeout=timeout,
            headers={"Accept": "application/json", "User-Agent": "ChainlatchAlertBot/1.0"},
        )
        response.raise_for_status()
        payload: Any = response.json()
    except (requests.RequestException, ValueError, OSError) as exc:
        raise PriceError(str(exc)) from exc
    if not isinstance(payload, dict):
        raise PriceError("Unexpected price payload")
    out: dict[str, float] = {}
    for coin_id in ids:
        entry = payload.get(coin_id)
        if isinstance(entry, dict) and isinstance(entry.get("usd"), (int, float)) and entry["usd"] > 0:
            out[coin_id] = float(entry["usd"])
    if ids and not out:
        raise PriceError("No prices returned (unknown coin id or rate limit)")
    return out


def known_coin_id(coin_id: str) -> bool:
    """Ask CoinGecko whether a coin id exists (used only when a ticker is not in our alias table)."""
    raw = (coin_id or "").strip().lower()
    if not raw:
        return False
    try:
        r = requests.get(COINS_LIST_URL, params={"include_platform": "false"}, timeout=25, headers={"User-Agent": "ChainlatchAlertBot/1.0"})
        r.raise_for_status()
        data = r.json()
        return isinstance(data, list) and any(isinstance(c, dict) and c.get("id") == raw for c in data)
    except (requests.RequestException, ValueError):
        return False
