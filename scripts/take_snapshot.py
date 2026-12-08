"""Save a dated snapshot of real CoinMarketCap data to snapshot/cmc_snapshot.json.

Run it while the API key still has Startup-plan access (historical quotes and the DEX API):

    python -m scripts.take_snapshot

The app falls back to this file, labelled with its date, when the plan later refuses a call.
Only public market data is written; the API key never leaves .env.
"""

import asyncio
import json
import sys
from datetime import UTC, datetime
from typing import Any

from app.cmc_client import CMCClient
from app.config import get_settings
from app.main import _is_stablecoin
from app.snapshot import SNAPSHOT_PATH

TOP_N = 24  # coins ranked by market cap (stablecoins excluded)
EXTRA_SYMBOLS = ["PEPE", "DOGE", "LINK"]  # quick-pick coins in the search tab
PAUSE_BETWEEN_COINS_S = 6  # stays under the plan's 50 requests/minute


async def _retry(make_call, attempts: int = 3):
    for i in range(attempts):
        try:
            return await make_call()
        except Exception as exc:  # rate limit or transient error
            if i == attempts - 1:
                raise
            print(f"  retrying after error: {exc}", file=sys.stderr)
            await asyncio.sleep(30)
    return None


def _slim_listing(item: dict[str, Any]) -> dict[str, Any]:
    usd = (item.get("quote") or {}).get("USD") or {}
    keep = ("price", "volume_24h", "percent_change_1h", "percent_change_24h", "percent_change_7d")
    keep += ("percent_change_30d", "market_cap", "last_updated")
    return {
        "id": item["id"],
        "name": item.get("name"),
        "symbol": item.get("symbol"),
        "slug": item.get("slug"),
        "cmc_rank": item.get("cmc_rank"),
        "tags": [t if isinstance(t, str) else t.get("slug") for t in item.get("tags") or []][:12],
        "quote": {"USD": {k: usd.get(k) for k in keep}},
    }


def _slim_quotes(quotes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for q in quotes:
        usd = (q.get("quote") or {}).get("USD") or {}
        if usd.get("price") is None:
            continue
        out.append(
            {
                "timestamp": q.get("timestamp"),
                "quote": {"USD": {"price": usd.get("price"), "volume_24h": usd.get("volume_24h")}},
            }
        )
    return out


def _slim_info(node: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": node.get("id"),
        "logo": node.get("logo"),
        "urls": {k: (node.get("urls") or {}).get(k, [])[:1] for k in ("website", "explorer", "twitter")},
        "contract_address": [
            {"contract_address": c.get("contract_address"), "platform": {"name": (c.get("platform") or {}).get("name")}}
            for c in node.get("contract_address") or []
        ][:8],
    }


async def main() -> None:
    if not get_settings().is_live_cmc:
        sys.exit("CMC_PRO_API_KEY is not set: nothing to snapshot.")

    cmc = CMCClient()
    listings_res = await cmc.get_listings(limit=60)
    if listings_res.get("mode") != "live":
        sys.exit(f"Listings did not come from the live API: {listings_res.get('warning')}")

    ranked = [x for x in listings_res["data"] if not _is_stablecoin(x)][:TOP_N]
    assets = [_slim_listing(x) for x in ranked]
    for sym in EXTRA_SYMBOLS:
        if not any(a["symbol"] == sym for a in assets):
            item = await cmc.resolve_asset_async(sym)
            if item and item.get("quote"):
                assets.append(_slim_listing(item))

    snapshot: dict[str, Any] = {
        "taken_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "source": "CoinMarketCap Pro API",
        "listings": assets,
        "history": {},
        "info": {},
        "dex": {},
        "fear_greed": {},
    }

    fg = await cmc.get_fear_and_greed()
    if fg.get("mode") == "live":
        snapshot["fear_greed"] = fg["data"]

    for n, asset in enumerate(assets, 1):
        aid = asset["id"]
        price = asset["quote"]["USD"]["price"]
        hist = await _retry(lambda aid=aid, price=price: cmc.get_historical_quotes(aid, days=180, live_price=price))
        if hist and hist.get("source") == "cmc":
            snapshot["history"][str(aid)] = _slim_quotes(hist["quotes"])

        info = await _retry(lambda aid=aid: cmc.get_asset_info(aid))
        if info and info.get("mode") == "live":
            snapshot["info"][str(aid)] = _slim_info(info["data"])
            dex = await cmc.get_dex_markets(aid, info["data"])
            if dex.get("pairs") and not dex.get("snapshot_at"):
                snapshot["dex"][str(aid)] = dex["pairs"]

        h = len(snapshot["history"].get(str(aid), []))
        d = len(snapshot["dex"].get(str(aid), []))
        print(f"[{n:>2}/{len(assets)}] {asset['symbol']:<6} history={h:>3}  dex_pairs={d}")
        await asyncio.sleep(PAUSE_BETWEEN_COINS_S)

    SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    SNAPSHOT_PATH.write_text(json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    kb = SNAPSHOT_PATH.stat().st_size / 1024
    counts = f"{len(snapshot['history'])} histories, {len(snapshot['dex'])} DEX lists"
    print(f"Saved {SNAPSHOT_PATH} ({kb:.0f} KB): {counts}")


if __name__ == "__main__":
    asyncio.run(main())
