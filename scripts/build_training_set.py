"""Download 12 months of real daily prices from CoinMarketCap to train Vela's model.

    python -m scripts.build_training_set

Writes snapshot/training_history.json: compact arrays per coin (dates, prices, volumes).
Twelve months is the most the hackathon Startup plan allows. No secrets are written.
"""

import asyncio
import json
import sys
from datetime import UTC, datetime, timedelta

from app.cmc_client import CMCClient, _extract_quotes
from app.config import get_settings
from app.snapshot import SNAPSHOT_PATH
from app.snapshot import listings as snapshot_listings

OUT_PATH = SNAPSHOT_PATH.parent / "training_history.json"
DAYS = 364  # the plan allows 12 months of history
ENDPOINT = "/v3/cryptocurrency/quotes/historical"


async def main() -> None:
    settings = get_settings()
    if not settings.is_live_cmc:
        sys.exit("CMC_PRO_API_KEY is not set.")
    coins = snapshot_listings()
    if not coins:
        sys.exit("Run scripts.take_snapshot first: the coin list comes from it.")

    cmc = CMCClient()
    end = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    params_base = {
        "time_start": (end - timedelta(days=DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "time_end": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "interval": "daily",
        "convert": "USD",
    }
    out = {"taken_at": datetime.now(UTC).isoformat(timespec="seconds"), "days": DAYS, "coins": {}}

    for n, coin in enumerate(coins, 1):
        params = {"id": coin["id"], **params_base}
        data = None
        for attempt in range(3):
            try:
                data, _ = await cmc._request_live(ENDPOINT, params, ttl_seconds=86400)
                break
            except Exception as exc:
                if attempt == 2:
                    raise
                print(f"  retry {coin['symbol']}: {exc}", file=sys.stderr)
                await asyncio.sleep(30)
        quotes = _extract_quotes(data, coin["id"])
        dates, prices, volumes = [], [], []
        for q in quotes:
            usd = (q.get("quote") or {}).get("USD") or {}
            if usd.get("price"):
                dates.append(str(q.get("timestamp"))[:10])
                prices.append(round(float(usd["price"]), 10))
                volumes.append(round(float(usd.get("volume_24h") or 0.0), 2))
        out["coins"][str(coin["id"])] = {
            "symbol": coin["symbol"],
            "name": coin["name"],
            "dates": dates,
            "prices": prices,
            "volumes": volumes,
        }
        print(f"[{n:>2}/{len(coins)}] {coin['symbol']:<6} {len(prices)} days")
        await asyncio.sleep(2)

    OUT_PATH.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print(f"Saved {OUT_PATH} ({OUT_PATH.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    asyncio.run(main())
