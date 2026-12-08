"""Async CoinMarketCap Pro API client with smart TTL caching and API call tracing."""

import asyncio
from collections import deque
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from app import snapshot
from app.cache import SimpleDiskCache
from app.config import get_settings
from app.preview_data import (
    PREVIEW_ASSETS,
    get_preview_fear_greed,
    get_preview_historical,
    get_preview_info,
    get_preview_listings,
    get_preview_market_pairs,
)

# CMC DEX API: networks/DEXes verified to answer on the hackathon Startup plan.
DEX_BY_NETWORK: dict[str, list[str]] = {
    "ethereum": ["uniswap-v3"],
    "solana": ["raydium-clmm", "orca"],
    "base": ["uniswap-v3-base", "aerodrome-slipstream"],
}
# /v2/cryptocurrency/info platform name -> DEX network slug
DEX_NETWORKS: dict[str, str] = {"ethereum": "ethereum", "solana": "solana", "base": "base"}
# Native coins trade on-chain as their wrapped token.
WRAPPED_NATIVES: dict[int, list[tuple[str, str]]] = {
    1: [("ethereum", "0x2260fac5e5542a773aa44fbcfedf7c193bc2c599")],  # WBTC
    1027: [
        ("ethereum", "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"),
        ("base", "0x4200000000000000000000000000000000000006"),
    ],  # WETH
    5426: [("solana", "So11111111111111111111111111111111111111112")],  # wSOL
}


class CMCClient:
    """Wrapper around CoinMarketCap Pro API endpoints with graceful preview fallback."""

    def __init__(self) -> None:
        self.cache = SimpleDiskCache()
        self.call_log: deque[dict[str, Any]] = deque(maxlen=200)
        self.unsupported_endpoints: set[str] = set()

    def _record_call(
        self,
        endpoint: str,
        params: dict[str, Any],
        mode: str,
        from_cache: bool,
        status_info: dict[str, Any] | None = None,
        sample_snippet: Any = None,
    ) -> None:
        self.call_log.appendleft(
            {
                "timestamp": datetime.now(UTC).isoformat(),
                "endpoint": endpoint,
                "params": params,
                "mode": mode,
                "from_cache": from_cache,
                # A cache hit spends nothing, whatever the original response cost.
                "credit_count": 0 if from_cache or mode == "preview" else (status_info or {}).get("credit_count", 1),
                "elapsed_ms": (status_info or {}).get("elapsed", 0),
                "error_code": (status_info or {}).get("error_code", 0),
                "sample_snippet": sample_snippet,
            }
        )

    async def _request_live(self, endpoint: str, params: dict[str, Any], ttl_seconds: int) -> tuple[Any, bool]:
        settings = get_settings()
        cache_key = f"live:{endpoint}:{sorted(params.items())}"
        cached = self.cache.get(cache_key, ttl_seconds)
        if cached is not None:
            self._record_call(
                endpoint,
                params,
                mode="live",
                from_cache=True,
                status_info=cached.get("status"),
                sample_snippet=_trim_snippet(cached.get("data")),
            )
            return cached.get("data"), True

        if endpoint in self.unsupported_endpoints:
            raise RuntimeError(f"CMC {endpoint}: not included in the current plan")

        url = f"{settings.cmc_base_url}{endpoint}"
        headers = {
            "X-CMC_PRO_API_KEY": settings.cmc_pro_api_key.strip(),
            "Accept": "application/json",
        }
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(url, headers=headers, params=params)
            try:
                payload = resp.json()
            except ValueError:
                payload = {}
            status_info = payload.get("status") or {}
            if resp.status_code >= 400 or status_info.get("error_code", 0) not in (0, "0", None):
                msg = status_info.get("error_message") or f"HTTP {resp.status_code}"
                raise RuntimeError(f"CMC {endpoint}: {msg}")
        except Exception as exc:
            if _is_plan_error(exc):
                self.unsupported_endpoints.add(endpoint)
            self._record_call(
                endpoint,
                params,
                mode="error",
                from_cache=False,
                status_info={"credit_count": 0, "error_code": 1},
                sample_snippet={"error": str(exc)},
            )
            raise

        self.cache.set(cache_key, payload)
        self._record_call(
            endpoint,
            params,
            mode="live",
            from_cache=False,
            status_info=status_info,
            sample_snippet=_trim_snippet(payload.get("data")),
        )
        return payload.get("data"), False

    async def get_listings(self, limit: int = 20) -> dict[str, Any]:
        settings = get_settings()
        endpoint = "/v1/cryptocurrency/listings/latest"
        params = {"start": 1, "limit": limit, "convert": "USD"}

        if settings.is_live_cmc:
            try:
                data, cached = await self._request_live(endpoint, params, settings.cache_ttl_listings_seconds)
                return {"mode": "live", "cached": cached, "endpoint": endpoint, "data": data}
            except Exception as exc:
                if snapshot.available():
                    return {
                        "mode": "snapshot",
                        "snapshot_at": snapshot.taken_at(),
                        "endpoint": endpoint,
                        "data": snapshot.listings()[:limit],
                    }
                return {
                    "mode": "preview",
                    "warning": f"No se pudo consultar CMC en vivo ({exc}). Mostrando vista previa.",
                    "endpoint": endpoint,
                    "data": get_preview_listings()[:limit],
                }

        data = get_preview_listings()[:limit]
        self._record_call(endpoint, params, mode="preview", from_cache=False, sample_snippet=_trim_snippet(data))
        return {"mode": "preview", "cached": False, "endpoint": endpoint, "data": data}

    async def get_gainers_losers(self, time_period: str = "24h", limit: int = 10) -> dict[str, Any]:
        """Use Startup-tier /v1/cryptocurrency/trending/gainers-losers or fallback cleanly to listings sort."""
        settings = get_settings()
        endpoint = "/v1/cryptocurrency/trending/gainers-losers"
        if settings.is_live_cmc:
            try:
                gainers_data, _ = await self._request_live(
                    endpoint,
                    {
                        "limit": limit,
                        "time_period": time_period,
                        "sort": f"percent_change_{time_period}",
                        "sort_dir": "desc",
                        "convert": "USD",
                    },
                    settings.cache_ttl_listings_seconds,
                )
                losers_data, _ = await self._request_live(
                    endpoint,
                    {
                        "limit": limit,
                        "time_period": time_period,
                        "sort": f"percent_change_{time_period}",
                        "sort_dir": "asc",
                        "convert": "USD",
                    },
                    settings.cache_ttl_listings_seconds,
                )
                return {
                    "mode": "live",
                    "endpoint": endpoint,
                    "gainers": gainers_data,
                    "losers": losers_data,
                }
            except Exception:
                # Fallback to sorting top listings if plan doesn't support gainers-losers
                listings = (await self.get_listings(limit=30))["data"]
                key = f"percent_change_{time_period}"
                ordered = sorted(
                    listings,
                    key=lambda x: x.get("quote", {}).get("USD", {}).get(key) or 0.0,
                    reverse=True,
                )
                return {
                    "mode": "live",
                    "endpoint": "/v1/cryptocurrency/listings/latest",
                    "gainers": ordered[:limit],
                    "losers": list(reversed(ordered[-limit:])),
                }

        listings = get_preview_listings()
        key = f"percent_change_{time_period}"
        ordered = sorted(
            listings,
            key=lambda x: x.get("quote", {}).get("USD", {}).get(key) or 0.0,
            reverse=True,
        )
        return {
            "mode": "preview",
            "endpoint": endpoint,
            "gainers": ordered[:limit],
            "losers": list(reversed(ordered[-limit:])),
        }

    async def get_historical_quotes(
        self, asset_id: int, days: int = 180, live_price: float | None = None
    ) -> dict[str, Any]:
        """Daily history from CMC. Tries the full window, then a shorter one (plan limits),
        and only then falls back to a synthetic series rescaled to the live price and flagged."""
        settings = get_settings()
        endpoint = "/v3/cryptocurrency/quotes/historical"
        time_end = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)

        def _params(window: int) -> dict[str, Any]:
            return {
                "id": asset_id,
                "time_start": (time_end - timedelta(days=window)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "time_end": time_end.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "interval": "daily",
                "convert": "USD",
            }

        last_error = ""
        if settings.is_live_cmc:
            for window in dict.fromkeys((days, 90, 30)):
                if window > days:
                    continue
                try:
                    data, cached = await self._request_live(
                        endpoint, _params(window), settings.cache_ttl_historical_seconds
                    )
                    quotes = _extract_quotes(data, asset_id)
                    if len(quotes) >= 10:
                        return {
                            "mode": "live",
                            "source": "cmc",
                            "cached": cached,
                            "endpoint": endpoint,
                            "days": window,
                            "quotes": quotes,
                        }
                    last_error = f"solo {len(quotes)} puntos en {window}d"
                except Exception as exc:
                    last_error = str(exc)
                    if "API Key" in last_error or "rate limit" in last_error.lower():
                        break  # a shorter window will not help

        if settings.is_live_cmc and snapshot.history(asset_id):
            return {
                "mode": "snapshot",
                "source": "cmc_snapshot",
                "snapshot_at": snapshot.taken_at(),
                "cached": False,
                "endpoint": endpoint,
                "days": days,
                "quotes": _extend_to_today(snapshot.history(asset_id), live_price),
            }

        known = asset_id in {a["id"] for a in PREVIEW_ASSETS}
        quotes = get_preview_historical(asset_id, days=days)
        if live_price and live_price > 0 and quotes:
            quotes = _rescale_quotes(quotes, live_price)
        if not settings.is_live_cmc:
            self._record_call(
                endpoint, _params(days), mode="preview", from_cache=False, sample_snippet=_trim_snippet(quotes)
            )
        return {
            "mode": "preview",
            "source": "simulated" if known or not settings.is_live_cmc else "simulated_generic",
            "cached": False,
            "endpoint": endpoint,
            "days": days,
            "warning": last_error or None,
            "quotes": quotes,
        }

    async def get_market_pairs(self, asset_id: int, limit: int = 15) -> dict[str, Any]:
        settings = get_settings()
        endpoint = "/v2/cryptocurrency/market-pairs/latest"
        params = {
            "id": asset_id,
            "limit": limit,
            "aux": "num_market_pairs,category,fee_type,market_url,effective_liquidity",
            "convert": "USD",
        }

        if settings.is_live_cmc:
            try:
                data, cached = await self._request_live(endpoint, params, settings.cache_ttl_markets_seconds)
                return {"mode": "live", "cached": cached, "endpoint": endpoint, "data": data}
            except Exception as exc:
                return {
                    "mode": "preview",
                    "warning": f"No se pudieron consultar los mercados en CMC ({exc})",
                    "endpoint": endpoint,
                    "data": {"market_pairs": []},  # never mix demo prices into live mode
                }

        data = get_preview_market_pairs(asset_id) if _is_preview_asset(asset_id) else {"market_pairs": []}
        self._record_call(endpoint, params, mode="preview", from_cache=False, sample_snippet=_trim_snippet(data))
        return {"mode": "preview", "cached": False, "endpoint": endpoint, "data": data}

    async def get_dex_markets(self, asset_id: int, info: dict[str, Any] | None, limit: int = 8) -> dict[str, Any]:
        """Real on-chain pairs via CMC DEX API (/v4/dex/spot-pairs/latest).

        Uses the token contracts from /v2/cryptocurrency/info (or the wrapped version of
        native coins such as BTC/ETH/SOL) on the networks CMC DEX supports."""
        settings = get_settings()
        endpoint = "/v4/dex/spot-pairs/latest"
        if not settings.is_live_cmc:
            return {"endpoint": endpoint, "pairs": []}

        targets: list[tuple[str, str]] = list(WRAPPED_NATIVES.get(asset_id, []))
        for c in (info or {}).get("contract_address") or []:
            net = DEX_NETWORKS.get(((c.get("platform") or {}).get("name") or "").strip().lower())
            addr = (c.get("contract_address") or "").strip()
            if net and addr and (net, addr) not in targets:
                targets.append((net, addr))
        targets = targets[:2]  # keep credit usage low: at most 2 networks

        calls = []
        for net, addr in targets:
            for dex in DEX_BY_NETWORK[net]:
                params = {
                    "network_slug": net,
                    "dex_slug": dex,
                    "base_asset_contract_address": addr,
                }
                calls.append((net, self._request_live(endpoint, params, settings.cache_ttl_markets_seconds)))

        results = await asyncio.gather(*[c for _, c in calls], return_exceptions=True)
        if calls and all(isinstance(r, Exception) for r in results) and snapshot.dex_pairs(asset_id):
            return {"endpoint": endpoint, "pairs": snapshot.dex_pairs(asset_id), "snapshot_at": snapshot.taken_at()}
        pairs: list[dict[str, Any]] = []
        seen: set[str] = set()
        for (net, _), res in zip(calls, results, strict=True):
            if isinstance(res, Exception):
                continue
            data, _cached = res
            for p in data or []:
                q = (p.get("quote") or [{}])[0] or {}
                price = float(q.get("price") or 0)
                vol = float(q.get("volume_24h") or 0)
                pair_addr = p.get("contract_address") or ""
                if price <= 0 or vol <= 0 or pair_addr in seen:
                    continue
                seen.add(pair_addr)
                pairs.append(
                    {
                        "dex_slug": p.get("dex_slug") or "",
                        "dex_id": p.get("dex_id") or "",
                        "network": net,
                        "name": p.get("name") or "",
                        "price": price,
                        "volume_24h": vol,
                        "liquidity": float(q.get("liquidity") or 0),
                        "url": f"https://coinmarketcap.com/dexscan/{net}/{pair_addr}/",
                    }
                )
        pairs.sort(key=lambda x: x["volume_24h"], reverse=True)
        return {"endpoint": endpoint, "pairs": pairs[:limit]}

    async def get_asset_info(self, asset_id: int) -> dict[str, Any]:
        settings = get_settings()
        endpoint = "/v2/cryptocurrency/info"
        params = {"id": asset_id}

        if settings.is_live_cmc:
            try:
                data, cached = await self._request_live(endpoint, params, settings.cache_ttl_info_seconds)
                node = data.get(str(asset_id)) if isinstance(data, dict) else None
                if node:
                    return {"mode": "live", "cached": cached, "endpoint": endpoint, "data": node}
            except Exception:
                pass
            if snapshot.info(asset_id):
                return {"mode": "snapshot", "cached": False, "endpoint": endpoint, "data": snapshot.info(asset_id)}

        data = get_preview_info(asset_id) if _is_preview_asset(asset_id) else {}
        self._record_call(endpoint, params, mode="preview", from_cache=False, sample_snippet=_trim_snippet(data))
        return {"mode": "preview", "cached": False, "endpoint": endpoint, "data": data}

    async def get_fear_and_greed(self) -> dict[str, Any]:
        settings = get_settings()
        endpoint = "/v3/fear-and-greed/latest"
        if settings.is_live_cmc:
            try:
                data, cached = await self._request_live(endpoint, {}, settings.cache_ttl_fear_greed_seconds)
                return {"mode": "live", "cached": cached, "endpoint": endpoint, "data": data}
            except Exception:
                pass

        # Try CMC public keyless endpoint as a real-data bonus even before key setup
        cache_key = "public:fear-greed"
        cached_pub = self.cache.get(cache_key, settings.cache_ttl_fear_greed_seconds)
        if cached_pub is not None:
            return {
                "mode": "live_public",
                "cached": True,
                "endpoint": "/public-api/v3/fear-and-greed/latest",
                "data": cached_pub,
            }

        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                r = await client.get("https://pro-api.coinmarketcap.com/public-api/v3/fear-and-greed/latest")
                if r.status_code == 200:
                    payload = r.json()
                    fg_data = payload.get("data")
                    if fg_data:
                        self.cache.set(cache_key, fg_data)
                        self._record_call(
                            "/public-api/v3/fear-and-greed/latest",
                            {},
                            mode="live_public",
                            from_cache=False,
                            status_info=payload.get("status"),
                            sample_snippet=fg_data,
                        )
                        return {
                            "mode": "live_public",
                            "cached": False,
                            "endpoint": "/public-api/v3/fear-and-greed/latest",
                            "data": fg_data,
                        }
        except Exception:
            pass

        if settings.is_live_cmc and snapshot.fear_greed():
            return {"mode": "snapshot", "cached": False, "endpoint": endpoint, "data": snapshot.fear_greed()}

        fg = get_preview_fear_greed()
        self._record_call(endpoint, {}, mode="preview", from_cache=False, sample_snippet=fg)
        return {"mode": "preview", "cached": False, "endpoint": endpoint, "data": fg}

    async def resolve_asset_async(self, query: str) -> dict[str, Any] | None:
        """Resolve symbol, slug, name or CMC ID against cached/live listings or /v1/cryptocurrency/map."""
        q = query.strip()
        if not q:
            return None
        q_low = q.lower()

        listings_res = await self.get_listings(limit=50)
        listings = listings_res.get("data") or []
        for item in listings:
            if (
                (q.isdigit() and int(q) == item.get("id"))
                or (item.get("symbol") or "").lower() == q_low
                or (item.get("slug") or "").lower() == q_low
                or (item.get("name") or "").lower() == q_low
            ):
                return item

        settings = get_settings()
        if settings.is_live_cmc:
            try:
                param = {"id": int(q)} if q.isdigit() else {"symbol": q.upper()}
                endpoint = "/v2/cryptocurrency/quotes/latest"
                data, _ = await self._request_live(
                    endpoint, {**param, "convert": "USD"}, settings.cache_ttl_listings_seconds
                )
                if isinstance(data, dict):
                    first = next(iter(data.values()), None)
                    if isinstance(first, list) and first:
                        return first[0]
                    if isinstance(first, dict):
                        return first
            except Exception:
                pass

            try:
                map_data, _ = await self._request_live(
                    "/v1/cryptocurrency/map", {"symbol": q.upper(), "limit": 5}, settings.cache_ttl_info_seconds
                )
                if isinstance(map_data, list) and map_data:
                    cid = map_data[0]["id"]
                    q_data, _ = await self._request_live(
                        "/v2/cryptocurrency/quotes/latest",
                        {"id": cid, "convert": "USD"},
                        settings.cache_ttl_listings_seconds,
                    )
                    if isinstance(q_data, dict):
                        node = q_data.get(str(cid))
                        if isinstance(node, dict):
                            return node
            except Exception:
                pass

        for item in get_preview_listings():
            if (
                (q.isdigit() and int(q) == item.get("id"))
                or (item.get("symbol") or "").lower() == q_low
                or (item.get("slug") or "").lower() == q_low
                or (item.get("name") or "").lower() == q_low
            ):
                return item
        return None

    async def search_assets(self, query: str, limit: int = 8) -> list[dict[str, Any]]:
        q = query.strip().lower()
        listings_res = await self.get_listings(limit=50)
        listings = listings_res.get("data") or []
        if not q:
            return listings[:limit]
        matches = [
            item
            for item in listings
            if q in (item.get("symbol") or "").lower()
            or q in (item.get("name") or "").lower()
            or q in (item.get("slug") or "").lower()
        ]
        if matches:
            return matches[:limit]

        settings = get_settings()
        if settings.is_live_cmc:
            try:
                map_data, _ = await self._request_live(
                    "/v1/cryptocurrency/map",
                    {"symbol": query.strip().upper(), "limit": limit},
                    settings.cache_ttl_info_seconds,
                )
                if isinstance(map_data, list) and map_data:
                    return [
                        {
                            "id": m["id"],
                            "name": m["name"],
                            "symbol": m["symbol"],
                            "slug": m.get("slug", ""),
                            "cmc_rank": m.get("rank"),
                            "quote": {},
                        }
                        for m in map_data[:limit]
                    ]
            except Exception:
                pass
        return []


def _trim_snippet(data: Any) -> Any:
    if isinstance(data, list):
        return data[:2]
    if isinstance(data, dict):
        if "market_pairs" in data and isinstance(data["market_pairs"], list):
            copy = dict(data)
            copy["market_pairs"] = data["market_pairs"][:2]
            return copy
        return data
    return data


def _is_plan_error(exc: Exception) -> bool:
    """CMC answers 1006 ("Your API Key subscription plan doesn't support this endpoint")."""
    msg = str(exc)
    return "plan doesn't support" in msg or "subscription plan" in msg


def _extend_to_today(quotes: list[dict[str, Any]], live_price: float | None) -> list[dict[str, Any]]:
    """Append today's live price to a snapshot series so the chart and stats end today."""
    if not quotes or not live_price or live_price <= 0:
        return quotes
    last_ts = str(quotes[-1].get("timestamp") or "")
    today = datetime.now(UTC)
    if last_ts[:10] == today.strftime("%Y-%m-%d"):
        return quotes
    point = {"timestamp": today.isoformat(), "quote": {"USD": {"price": live_price}}}
    return [*quotes, point]


def _is_preview_asset(asset_id: int) -> bool:
    return any(a["id"] == asset_id for a in PREVIEW_ASSETS)


def _extract_quotes(data: Any, asset_id: int) -> list[dict[str, Any]]:
    """Handle the shapes CMC uses for historical quotes (keyed by id, list, or flat)."""
    node: Any = data
    if isinstance(data, dict):
        if "quotes" in data:
            node = data
        else:
            node = data.get(str(asset_id)) or data.get(asset_id) or next(iter(data.values()), None)
    if isinstance(node, list):
        node = next((n for n in node if isinstance(n, dict) and n.get("id") == asset_id), node[0] if node else None)
    if isinstance(node, dict):
        quotes = node.get("quotes") or []
        return [q for q in quotes if isinstance(q, dict)]
    return []


def _rescale_quotes(quotes: list[dict[str, Any]], live_price: float) -> list[dict[str, Any]]:
    """Scale a synthetic series so it ends at the live price (keeps the shape, avoids absurd z-scores)."""
    last = ((quotes[-1].get("quote") or {}).get("USD") or {}).get("price") or 0
    if not last:
        return quotes
    factor = live_price / float(last)
    out = []
    for q in quotes:
        usd = dict((q.get("quote") or {}).get("USD") or {})
        if usd.get("price") is not None:
            usd["price"] = float(usd["price"]) * factor
        out.append({**q, "quote": {"USD": usd}})
    return out
