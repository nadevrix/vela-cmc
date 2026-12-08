"""FastAPI server for Vela — Statistical Crypto Radar & Market Router powered by CoinMarketCap API."""

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import ai_model, snapshot
from app.cmc_client import CMCClient
from app.config import STATIC_DIR, get_settings
from app.notifier import (
    evaluate_and_dispatch_alerts,
    get_alert_history,
    get_alert_rules,
    save_alert_rules,
    send_external_push,
)
from app.stats_engine import analyze_asset, simulate_signal_strategy

log = logging.getLogger("vela")
cmc = CMCClient()
monitor_state: dict[str, Any] = {"interval_minutes": 0, "last_run": None, "last_triggered": 0, "last_error": None}


async def _alert_monitor_loop(interval_minutes: int) -> None:
    """Background market watcher: evaluates the radar periodically and pushes alerts (with cooldown)."""
    await asyncio.sleep(20)
    while True:
        try:
            emitted = await _evaluate_alerts(force_best_if_none=False, respect_cooldown=True)
            monitor_state.update(last_run=datetime.now(UTC).isoformat(), last_triggered=len(emitted), last_error=None)
        except Exception as exc:  # keep the loop alive whatever happens
            monitor_state.update(last_run=datetime.now(UTC).isoformat(), last_error=str(exc))
            log.warning("Monitor de alertas falló: %s", exc)
        await asyncio.sleep(interval_minutes * 60)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await asyncio.to_thread(ai_model.trained)
    interval = get_settings().alert_interval_minutes
    monitor_state["interval_minutes"] = interval
    task = asyncio.create_task(_alert_monitor_loop(interval)) if interval > 0 else None
    yield
    if task:
        task.cancel()


app = FastAPI(
    title="Vela CMC API",
    description="Radar estadístico cripto en lenguaje claro y buscador de mercados con la API de CoinMarketCap.",
    version="0.2.0",
    lifespan=lifespan,
)

STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class AlertRulesPatch(BaseModel):
    enabled: bool | None = None
    min_probability_pct: int | None = None
    drop_24h_threshold_pct: float | None = None
    surge_24h_threshold_pct: float | None = None
    ntfy_topic: str | None = None


class EvaluateAlertsRequest(BaseModel):
    force_best_if_none: bool = True
    ntfy_topic: str | None = None


class TestPushRequest(BaseModel):
    ntfy_topic: str | None = None
    symbol: str = "ETH"


# Entry points must always be revalidated so a new deploy is picked up at once;
# CSS/JS are referenced with a ?v= version and can be cached normally.
NO_CACHE = {"Cache-Control": "no-cache"}


@app.get("/", include_in_schema=False)
async def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html", headers=NO_CACHE)


@app.get("/manifest.json", include_in_schema=False)
async def serve_manifest() -> FileResponse:
    return FileResponse(STATIC_DIR / "manifest.json", media_type="application/manifest+json", headers=NO_CACHE)


@app.get("/sw.js", include_in_schema=False)
async def serve_sw() -> FileResponse:
    return FileResponse(STATIC_DIR / "sw.js", media_type="application/javascript", headers=NO_CACHE)


@app.get("/api/health")
async def health() -> dict[str, Any]:
    settings = get_settings()
    return {
        "status": "ok",
        "cmc_mode": "live" if settings.is_live_cmc else "preview",
        "has_api_key": settings.is_live_cmc,
        "python_libs": {"pandas": pd.__version__, "numpy": np.__version__},
        "notifications": {
            "ntfy_configured": bool(get_alert_rules().get("ntfy_topic")),
            "telegram_configured": bool(settings.telegram_bot_token and settings.telegram_chat_id),
        },
        "monitor": monitor_state,
    }


@app.get("/api/radar")
async def radar(limit: int = Query(default=10, ge=3, le=20)) -> dict[str, Any]:
    listings_res, fg_res, movers_res = await asyncio.gather(
        cmc.get_listings(limit=limit + 6),
        cmc.get_fear_and_greed(),
        cmc.get_gainers_losers(time_period="24h", limit=5),
    )
    # Stablecoins have no "discount" or "rally" worth signalling: keep them out of the radar.
    listings = [x for x in (listings_res.get("data") or []) if not _is_stablecoin(x)][:limit]
    fg_data = fg_res.get("data") or {}

    hist_results = await asyncio.gather(
        *[cmc.get_historical_quotes(item["id"], days=180, live_price=_live_price(item)) for item in listings]
    )
    btc_quotes = await _btc_quotes(listings, hist_results)

    analyzed = [
        _with_ai(
            _with_history_meta(analyze_asset(item, hist.get("quotes") or [], fear_greed=fg_data), hist),
            hist.get("quotes") or [],
            btc_quotes,
        )
        for item, hist in zip(listings, hist_results, strict=True)
    ]

    # Sort radar opportunities first (discounts with highest probability/score), while keeping full list
    opportunities = sorted(
        analyzed,
        key=lambda x: (
            x["simple"]["tone"] == "positive",  # discounts with solid historical rebound first
            x["regime"] == "discount",
            x["opportunity_score"],
        ),
        reverse=True,
    )

    return {
        "mode": "live" if listings_res.get("mode") == "snapshot" else listings_res.get("mode", "preview"),
        "warning": listings_res.get("warning"),
        "data_as_of": listings_res.get("snapshot_at")
        or next((a["history"]["as_of"] for a in analyzed if a["history"].get("as_of")), None),
        "fear_greed": {
            "value": int(fg_data.get("value") or 50),
            "classification": fg_data.get("value_classification") or "Neutral",
            "label_es": _translate_fg(fg_data.get("value_classification") or "Neutral"),
            "mode": fg_res.get("mode"),
        },
        "assets": opportunities,
        "movers": {
            "gainers": [_compact_mover(x) for x in (movers_res.get("gainers") or []) if not _is_stablecoin(x)][:5],
            "losers": [_compact_mover(x) for x in (movers_res.get("losers") or []) if not _is_stablecoin(x)][:5],
        },
    }


@app.get("/api/asset/{query}")
async def asset_detail(query: str) -> dict[str, Any]:
    listing_item = await cmc.resolve_asset_async(query)
    if not listing_item:
        raise HTTPException(status_code=404, detail=f"No se encontró el activo '{query}'")

    asset_id = int(listing_item["id"])
    hist_res, pairs_res, info_res, fg_res = await asyncio.gather(
        cmc.get_historical_quotes(asset_id, days=180, live_price=_live_price(listing_item)),
        cmc.get_market_pairs(asset_id, limit=12),
        cmc.get_asset_info(asset_id),
        cmc.get_fear_and_greed(),
    )

    analyzed = _with_ai(
        _with_history_meta(
            analyze_asset(listing_item, hist_res.get("quotes") or [], fear_greed=fg_res.get("data")),
            hist_res,
        ),
        hist_res.get("quotes") or [],
        await _btc_quotes([listing_item], [hist_res]),
    )

    info_data = info_res.get("data") or {}
    urls = info_data.get("urls") or {}
    markets, markets_source = await _buy_markets(asset_id, analyzed["price"] or 1.0, pairs_res, info_data)

    return {
        "mode": "live" if get_settings().is_live_cmc else "preview",
        "asset": analyzed,
        "simulation": simulate_signal_strategy(hist_res.get("quotes") or [], analyzed["price"]),
        "markets_warning": pairs_res.get("warning") if not markets else None,
        "markets_source": markets_source,
        "markets_as_of": snapshot.taken_at() if markets_source == "dex_snapshot" else None,
        "cmc_markets_url": f"https://coinmarketcap.com/currencies/{analyzed.get('slug') or asset_id}/#Markets",
        "info": {
            "logo": info_data.get("logo") or f"https://s2.coinmarketcap.com/static/img/coins/64x64/{asset_id}.png",
            "description": info_data.get("description") or "",
            "website": (urls.get("website") or [""])[0],
            "explorer": (urls.get("explorer") or [""])[0],
            "twitter": (urls.get("twitter") or [""])[0],
        },
        "markets": markets,
        "endpoints_used": [
            "/v1/cryptocurrency/listings/latest",
            "/v3/cryptocurrency/quotes/historical",
            "/v2/cryptocurrency/market-pairs/latest?aux=market_url",
            "/v4/dex/spot-pairs/latest",
            "/v2/cryptocurrency/info",
            "/v3/fear-and-greed/latest",
        ],
    }


@app.get("/api/ai")
async def ai_overview() -> dict[str, Any]:
    """Vela AI: walk-forward report card, autopilot track record and today's ranking."""
    card = ai_model.model_card()
    if card is None:
        raise HTTPException(status_code=503, detail="El modelo no está disponible")
    radar_data = await radar(limit=12)
    today = sorted(
        (
            {
                "id": a["id"],
                "symbol": a["symbol"],
                "name": a["name"],
                "price": a["price"],
                "percent_change_24h": a["percent_change_24h"],
                **a["ai"],
            }
            for a in radar_data["assets"]
            if a.get("ai")
        ),
        key=lambda x: -x["probability"],
    )
    return {**card, "confidence": _ai_confidence(card["evaluation"]), "today": today}


@app.get("/api/search")
async def search(q: str = Query(default="")) -> dict[str, Any]:
    results = await cmc.search_assets(q, limit=10)
    return {
        "query": q,
        "results": [
            {
                "id": item.get("id"),
                "name": item.get("name"),
                "symbol": item.get("symbol"),
                "slug": item.get("slug"),
                "cmc_rank": item.get("cmc_rank"),
                "price": ((item.get("quote") or {}).get("USD") or {}).get("price"),
                "percent_change_24h": ((item.get("quote") or {}).get("USD") or {}).get("percent_change_24h"),
            }
            for item in results
        ],
    }


@app.get("/api/alerts")
async def alerts_overview() -> dict[str, Any]:
    return {
        "rules": get_alert_rules(),
        "history": get_alert_history(limit=25),
    }


@app.post("/api/alerts/rules")
async def update_rules(payload: AlertRulesPatch) -> dict[str, Any]:
    updated = save_alert_rules(payload.model_dump())
    return {"rules": updated}


@app.post("/api/alerts/evaluate")
async def run_alert_evaluation(payload: EvaluateAlertsRequest) -> dict[str, Any]:
    if payload.ntfy_topic is not None:
        save_alert_rules({"ntfy_topic": payload.ntfy_topic.strip()})

    emitted = await _evaluate_alerts(force_best_if_none=payload.force_best_if_none, respect_cooldown=False)
    return {
        "triggered_count": len(emitted),
        "triggered": emitted,
        "history": get_alert_history(limit=25),
    }


async def _evaluate_alerts(force_best_if_none: bool, respect_cooldown: bool) -> list[dict[str, Any]]:
    radar_data = await radar(limit=10)
    assets = radar_data["assets"]

    # Direct buy link for the top candidates so phone notifications open the market straight away
    top = assets[:4]
    infos = await asyncio.gather(*[cmc.get_asset_info(a["id"]) for a in top])
    pairs = await asyncio.gather(*[cmc.get_market_pairs(a["id"], limit=1) for a in top])
    url_map: dict[int, str] = {}
    for a, inf, pr in zip(top, infos, pairs, strict=True):
        mk, _ = await _buy_markets(a["id"], a["price"] or 1.0, pr, inf.get("data") or {})
        url_map[a["id"]] = (mk[0]["market_url"] if mk else "") or (
            f"https://coinmarketcap.com/currencies/{a.get('slug') or a['id']}/"
        )

    return await evaluate_and_dispatch_alerts(
        assets,
        market_url_lookup=url_map,
        force_best_if_none=force_best_if_none,
        cooldown_hours=get_settings().alert_cooldown_hours if respect_cooldown else 0,
    )


@app.post("/api/alerts/test-push")
async def test_push(payload: TestPushRequest) -> dict[str, Any]:
    topic = (payload.ntfy_topic or "").strip()
    if topic:
        save_alert_rules({"ntfy_topic": topic})
    detail = await asset_detail(payload.symbol)
    asset = detail["asset"]
    markets = detail["markets"]
    top_url = markets[0]["market_url"] if markets else ""
    price_str = f"${asset['price']:,.4f}" if asset["price"] < 5 else f"${asset['price']:,.2f}"
    title = f"Prueba Vela · {asset['name']} ({asset['symbol']})"
    body = (
        f"Precio actual: {price_str}. {asset['simple']['badge']} — "
        f"{asset['simple']['probability_pct']}% histórico a 14d."
    )
    res = await send_external_push(title=title, body=body, click_url=top_url, ntfy_topic_override=topic)
    return {"title": title, "body": body, "market_url": top_url, **res}


@app.get("/api/inspector")
async def api_inspector() -> dict[str, Any]:
    settings = get_settings()
    return {
        "cmc_mode": "live" if settings.is_live_cmc else "preview",
        "base_url": settings.cmc_base_url,
        "calls": list(cmc.call_log),
    }


async def _buy_markets(
    asset_id: int, global_price: float, pairs_res: dict[str, Any], info_data: dict[str, Any]
) -> tuple[list[dict[str, Any]], str]:
    """Where to buy: CEX/DEX pairs from market-pairs; if the plan lacks it, on-chain pairs from the CMC DEX API."""
    markets: list[dict[str, Any]] = []
    for p in (pairs_res.get("data") or {}).get("market_pairs") or []:
        ex = p.get("exchange") or {}
        q_usd = (p.get("quote") or {}).get("USD") or {}
        pair_price = float(p.get("price") or q_usd.get("price") or 0.0)
        vol_24h = float(p.get("volume_24h") or q_usd.get("volume_24h") or 0.0)
        cat = (p.get("category") or "spot").lower()
        markets.append(
            {
                "exchange_name": ex.get("name", "Exchange"),
                "exchange_slug": ex.get("slug", ""),
                "logo": _exchange_logo(ex.get("id")),
                "network": "",
                "market_pair": p.get("market_pair", ""),
                "category": "DEX" if cat == "dex" else "Exchange",
                "price": pair_price,
                "diff_vs_global_pct": _diff_pct(pair_price, global_price),
                "volume_24h": vol_24h,
                "liquidity": None,
                "market_url": p.get("market_url") or "",
            }
        )
    if markets:
        markets.sort(key=lambda m: m["volume_24h"], reverse=True)
        return markets, "market_pairs"

    dex = await cmc.get_dex_markets(asset_id, info_data)
    for p in dex["pairs"]:
        markets.append(
            {
                "exchange_name": _pretty_dex(p["dex_slug"]),
                "exchange_slug": p["dex_slug"],
                "logo": _exchange_logo(p.get("dex_id")),
                "network": p["network"],
                "market_pair": f"{p['name']} en {p['network'].capitalize()}",
                "category": "DEX",
                "price": p["price"],
                "diff_vs_global_pct": _diff_pct(p["price"], global_price),
                "volume_24h": p["volume_24h"],
                "liquidity": p["liquidity"],
                "market_url": p["url"],
            }
        )
    if not markets:
        return markets, "none"
    return markets, ("dex_snapshot" if dex.get("snapshot_at") else "dex_api")


def _exchange_logo(exchange_id: Any) -> str:
    return f"https://s2.coinmarketcap.com/static/img/exchanges/64x64/{exchange_id}.png" if exchange_id else ""


def _diff_pct(price: float, ref: float) -> float:
    return round(((price - ref) / ref) * 100.0, 3) if price > 0 and ref > 0 else 0.0


def _pretty_dex(slug: str) -> str:
    names = {
        "uniswap-v3": "Uniswap v3",
        "uniswap-v3-base": "Uniswap v3 (Base)",
        "aerodrome-slipstream": "Aerodrome",
        "raydium-clmm": "Raydium CLMM",
        "orca": "Orca",
    }
    return names.get(slug, slug.replace("-", " ").title())


async def _btc_quotes(items: list[dict[str, Any]], hists: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Bitcoin's daily history (the market factor), reusing a fetched copy when possible."""
    for item, hist in zip(items, hists, strict=True):
        if int(item.get("id") or 0) == 1:
            return hist.get("quotes") or []
    btc = await cmc.get_historical_quotes(1, days=180)
    return btc.get("quotes") or []


def _with_ai(analyzed: dict[str, Any], quotes: list[dict[str, Any]], btc: list[dict[str, Any]]) -> dict[str, Any]:
    analyzed["ai"] = ai_model.predict(quotes, btc)
    return analyzed


def _ai_confidence(ev: dict[str, Any]) -> str:
    """How much to trust the model, from how it did on weeks it had not seen."""
    beats_naive = ev["accuracy"] > ev["naive_accuracy"]
    if ev["auc"] >= 0.6 and beats_naive:
        return "high"
    if ev["auc"] >= 0.55:
        return "medium"
    return "low"


def _is_stablecoin(item: dict[str, Any]) -> bool:
    tags = item.get("tags") or []
    return any((t if isinstance(t, str) else (t or {}).get("slug", "")) == "stablecoin" for t in tags)


def _live_price(item: dict[str, Any]) -> float:
    return float(((item.get("quote") or {}).get("USD") or {}).get("price") or 0.0)


def _with_history_meta(analyzed: dict[str, Any], hist: dict[str, Any]) -> dict[str, Any]:
    """Tell the UI whether the statistics come from real CMC history or a simulated series."""
    analyzed["history"] = {
        "source": hist.get("source", "simulated"),
        "days": hist.get("days"),
        "points": len(hist.get("quotes") or []),
        "warning": hist.get("warning"),
        "as_of": hist.get("snapshot_at"),
    }
    return analyzed


def _compact_mover(item: dict[str, Any]) -> dict[str, Any]:
    q = (item.get("quote") or {}).get("USD") or {}
    return {
        "id": item.get("id"),
        "name": item.get("name"),
        "symbol": item.get("symbol"),
        "price": float(q.get("price") or 0.0),
        "percent_change_24h": round(float(q.get("percent_change_24h") or 0.0), 2),
        "percent_change_7d": round(float(q.get("percent_change_7d") or 0.0), 2),
    }


def _translate_fg(classification: str) -> str:
    mapping = {
        "extreme fear": "Miedo Extremo",
        "fear": "Miedo",
        "neutral": "Neutral",
        "greed": "Codicia",
        "extreme greed": "Codicia Extrema",
    }
    return mapping.get(classification.strip().lower(), classification)
