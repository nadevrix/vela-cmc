"""Mobile alert evaluation & notification dispatcher (In-App + ntfy.sh + Telegram)."""

import html
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from app.config import DATA_DIR, get_settings

ALERTS_FILE = DATA_DIR / "alerts.json"
RULES_FILE = DATA_DIR / "alert_rules.json"


def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def _save_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def get_alert_rules() -> dict[str, Any]:
    settings = get_settings()
    saved = _load_json(RULES_FILE, {})
    return {
        "enabled": saved.get("enabled", True),
        "min_probability_pct": saved.get("min_probability_pct", 60),
        "drop_24h_threshold_pct": saved.get("drop_24h_threshold_pct", -5.0),
        "surge_24h_threshold_pct": saved.get("surge_24h_threshold_pct", 8.0),
        "ntfy_topic": saved.get("ntfy_topic", settings.ntfy_topic),
        "telegram_enabled": bool(settings.telegram_bot_token and settings.telegram_chat_id),
    }


def save_alert_rules(update: dict[str, Any]) -> dict[str, Any]:
    current = get_alert_rules()
    for k in ("enabled", "min_probability_pct", "drop_24h_threshold_pct", "surge_24h_threshold_pct", "ntfy_topic"):
        if k in update and update[k] is not None:
            current[k] = update[k]
    _save_json(RULES_FILE, current)
    return get_alert_rules()


def get_alert_history(limit: int = 20) -> list[dict[str, Any]]:
    history = _load_json(ALERTS_FILE, [])
    return history[:limit]


def _append_alert(alert: dict[str, Any]) -> None:
    history = _load_json(ALERTS_FILE, [])
    history.insert(0, alert)
    _save_json(ALERTS_FILE, history[:50])


async def send_external_push(
    title: str, body: str, click_url: str = "", ntfy_topic_override: str = ""
) -> dict[str, Any]:
    """Dispatch real mobile push via ntfy.sh and/or Telegram Bot if configured."""
    settings = get_settings()
    rules = get_alert_rules()
    ntfy_topic = (ntfy_topic_override or rules.get("ntfy_topic") or settings.ntfy_topic or "").strip()
    deliveries: list[str] = ["in_app"]
    errors: list[str] = []

    async with httpx.AsyncClient(timeout=8.0) as client:
        if ntfy_topic:
            try:
                headers = {"Title": title.encode("utf-8"), "Priority": "high"}
                if click_url:
                    headers["Click"] = click_url
                resp = await client.post(
                    f"https://ntfy.sh/{ntfy_topic}",
                    content=body.encode("utf-8"),
                    headers=headers,
                )
                if resp.status_code < 300:
                    deliveries.append(f"ntfy:{ntfy_topic}")
                else:
                    errors.append(f"ntfy status {resp.status_code}")
            except Exception as exc:
                errors.append(f"ntfy error: {exc}")

        if settings.telegram_bot_token and settings.telegram_chat_id:
            try:
                text = f"<b>{html.escape(title)}</b>\n{html.escape(body)}"
                if click_url:
                    text += f'\n\n<a href="{html.escape(click_url, quote=True)}">Ver mercado directo</a>'
                resp = await client.post(
                    f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage",
                    json={
                        "chat_id": settings.telegram_chat_id,
                        "text": text,
                        "parse_mode": "HTML",
                        "disable_web_page_preview": True,
                    },
                )
                if resp.status_code < 300:
                    deliveries.append("telegram")
                else:
                    errors.append(f"telegram status {resp.status_code}")
            except Exception as exc:
                errors.append(f"telegram error: {exc}")

    return {"deliveries": deliveries, "errors": errors}


def _in_cooldown(asset_id: Any, reason: str, cooldown_hours: float) -> bool:
    """True if the same asset already alerted for the same reason within the cooldown window."""
    if cooldown_hours <= 0:
        return False
    cutoff = datetime.now(UTC) - timedelta(hours=cooldown_hours)
    for past in _load_json(ALERTS_FILE, []):
        if past.get("asset_id") != asset_id or past.get("reason") != reason:
            continue
        try:
            if datetime.fromisoformat(past["timestamp"]) >= cutoff:
                return True
        except (KeyError, ValueError):
            continue
    return False


async def evaluate_and_dispatch_alerts(
    analyzed_assets: list[dict[str, Any]],
    market_url_lookup: dict[int, str] | None = None,
    force_best_if_none: bool = False,
    cooldown_hours: float = 0,
) -> list[dict[str, Any]]:
    """Evaluate all analyzed assets against rules and emit user-friendly Spanish mobile alerts."""
    rules = get_alert_rules()
    if not rules.get("enabled", True) and not force_best_if_none:
        return []

    drop_th = float(rules.get("drop_24h_threshold_pct", -5.0))
    surge_th = float(rules.get("surge_24h_threshold_pct", 8.0))
    min_prob = float(rules.get("min_probability_pct", 60))

    triggered: list[dict[str, Any]] = []
    for item in analyzed_assets:
        pct_24h = float(item.get("percent_change_24h") or 0.0)
        simple = item.get("simple") or {}
        prob = float(simple.get("probability_pct") or 0.0)
        regime = item.get("regime")

        reason = None
        if regime == "discount" and (pct_24h <= drop_th or prob >= min_prob):
            reason = "discount"
        elif regime == "overheated" and pct_24h >= surge_th:
            reason = "surge"

        if reason and not _in_cooldown(item.get("id"), reason, cooldown_hours):
            triggered.append((item, reason))

    if not triggered and force_best_if_none and analyzed_assets:
        best = max(analyzed_assets, key=lambda x: x.get("opportunity_score", 0))
        triggered.append((best, best.get("regime", "discount")))

    emitted: list[dict[str, Any]] = []
    for item, reason in triggered[:3]:
        symbol = item["symbol"]
        name = item["name"]
        price = item["price"]
        pct_24h = item["percent_change_24h"]
        simple = item["simple"]
        price_str = f"${price:,.4f}" if price < 5 else f"${price:,.2f}"
        market_url = (market_url_lookup or {}).get(item["id"], "")

        if reason == "discount":
            title = f"{name} ({symbol}) bajó a zona de oferta"
            body = (
                f"Precio actual: {price_str} ({pct_24h:+.1f}% hoy). "
                f"En el histórico, rebotó en {simple['probability_pct']}% de casos similares "
                f"(estimado a 14 días: {simple['estimated_move_pct']:+.1f}%)."
            )
        elif reason == "surge":
            title = f"{name} ({symbol}) subió fuerte ({pct_24h:+.1f}%)"
            body = (
                f"Precio actual: {price_str}. Está por encima de su rango habitual; "
                f"históricamente suele tomar un respiro en {simple['probability_pct']}% de casos parecidos."
            )
        else:
            title = f"Vela · {name} ({symbol}) en {price_str}"
            body = simple["action_hint"]

        push_res = await send_external_push(title=title, body=body, click_url=market_url)
        alert_record = {
            "id": f"{item['id']}-{int(datetime.now(UTC).timestamp())}",
            "timestamp": datetime.now(UTC).isoformat(),
            "asset_id": item["id"],
            "symbol": symbol,
            "name": name,
            "price": price,
            "percent_change_24h": pct_24h,
            "reason": reason,
            "title": title,
            "body": body,
            "market_url": market_url,
            "deliveries": push_res["deliveries"],
            "errors": push_res["errors"],
        }
        _append_alert(alert_record)
        emitted.append(alert_record)

    return emitted
