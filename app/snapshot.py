"""Read-only access to a dated snapshot of real CoinMarketCap data.

The hackathon key is upgraded to the Startup plan only until submissions close; afterwards it
reverts to Basic, which lacks historical quotes and the DEX API. `scripts/take_snapshot.py`
saves real responses while the key still has access, and the client falls back to them
(clearly labelled with their date) instead of to demo data. The file holds no secrets.
"""

import json
from functools import lru_cache
from typing import Any

from app.config import BASE_DIR

SNAPSHOT_PATH = BASE_DIR / "snapshot" / "cmc_snapshot.json"


@lru_cache(maxsize=1)
def _load() -> dict[str, Any]:
    try:
        return json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def available() -> bool:
    return bool(_load().get("listings"))


def taken_at() -> str:
    """ISO timestamp of when the snapshot was taken ('' if there is none)."""
    return _load().get("taken_at", "")


def listings() -> list[dict[str, Any]]:
    return list(_load().get("listings") or [])


def history(asset_id: int) -> list[dict[str, Any]]:
    return list((_load().get("history") or {}).get(str(asset_id)) or [])


def info(asset_id: int) -> dict[str, Any]:
    return dict((_load().get("info") or {}).get(str(asset_id)) or {})


def dex_pairs(asset_id: int) -> list[dict[str, Any]]:
    return list((_load().get("dex") or {}).get(str(asset_id)) or [])


def fear_greed() -> dict[str, Any]:
    return dict(_load().get("fear_greed") or {})
