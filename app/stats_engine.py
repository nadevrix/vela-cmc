"""Statistical engine powered by Pandas and NumPy.

Converts CoinMarketCap historical quotes into two synchronized layers:
1. 'simple': plain-Spanish insights, historical rebound probabilities, and estimated move ranges.
2. 'technical': Z-score, percentile, RSI-14, Bollinger Bands, volatility, drawdown, and backtest details.
"""

from typing import Any

import numpy as np
import pandas as pd


def _compute_rsi(series: pd.Series, period: int = 14) -> float:
    if len(series) < period + 1:
        return 50.0
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    last_loss = float(avg_loss.iloc[-1])
    last_gain = float(avg_gain.iloc[-1])
    if last_loss == 0.0:
        return 100.0 if last_gain > 0 else 50.0
    rs = last_gain / last_loss
    return float(100.0 - (100.0 / (1.0 + rs)))


def _non_overlapping_indices(mask: pd.Series, max_idx: int, min_gap: int = 5) -> list[int]:
    """Select historical indices matching a regime condition without double-counting consecutive days."""
    selected: list[int] = []
    last_idx = -min_gap - 1
    for idx in range(len(mask)):
        if idx > max_idx:
            break
        if bool(mask.iloc[idx]) and (idx - last_idx) >= min_gap:
            selected.append(idx)
            last_idx = idx
    return selected


def analyze_asset(
    listing_item: dict[str, Any],
    quotes: list[dict[str, Any]],
    fear_greed: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute statistical indicators and plain-Spanish recommendation from historical price series."""
    quote_usd = (listing_item.get("quote") or {}).get("USD") or {}
    current_price = float(quote_usd.get("price") or 0.0)
    volume_24h = float(quote_usd.get("volume_24h") or 0.0)
    pct_1h = float(quote_usd.get("percent_change_1h") or 0.0)
    pct_24h = float(quote_usd.get("percent_change_24h") or 0.0)
    pct_7d = float(quote_usd.get("percent_change_7d") or 0.0)
    pct_30d = float(quote_usd.get("percent_change_30d") or 0.0)
    market_cap = float(quote_usd.get("market_cap") or 0.0)

    rows = []
    for q in quotes:
        u = (q.get("quote") or {}).get("USD") or {}
        p = u.get("price")
        if p is None or float(p) <= 0:
            continue
        rows.append(
            {
                "timestamp": q.get("timestamp"),
                "price": float(p),
                "volume": float(u.get("volume") or u.get("volume_24h") or 0.0),
            }
        )

    df = pd.DataFrame(rows)
    if df.empty:
        df = pd.DataFrame([{"timestamp": "now", "price": max(current_price, 1.0), "volume": volume_24h}])

    df["dt"] = pd.to_datetime(df["timestamp"], errors="coerce", utc=True)
    df = df.sort_values("dt").reset_index(drop=True)

    # Sync latest point with live quote price if available
    if current_price > 0 and len(df) > 0:
        df.loc[df.index[-1], "price"] = current_price
        if volume_24h > 0:
            df.loc[df.index[-1], "volume"] = volume_24h
    elif len(df) > 0:
        current_price = float(df["price"].iloc[-1])

    prices = df["price"]
    volumes = df["volume"]

    w30 = min(30, len(df))
    w90 = min(90, len(df))
    w20 = min(20, len(df))

    df["ma_20"] = prices.rolling(window=w20, min_periods=1).mean()
    df["std_20"] = prices.rolling(window=w20, min_periods=1).std(ddof=0).replace(0, np.nan)
    df["upper_band"] = df["ma_20"] + 2.0 * df["std_20"].fillna(0.0)
    df["lower_band"] = (df["ma_20"] - 2.0 * df["std_20"].fillna(0.0)).clip(lower=0.0)

    df["ma_30"] = prices.rolling(window=w30, min_periods=5).mean()
    df["std_30"] = prices.rolling(window=w30, min_periods=5).std(ddof=0)
    df["z_30"] = ((prices - df["ma_30"]) / df["std_30"].replace(0, np.nan)).fillna(0.0)

    ma_30 = float(prices.tail(w30).mean())
    std_30 = float(prices.tail(w30).std(ddof=0)) or max(current_price * 0.02, 1e-9)
    z_score_30 = float((current_price - ma_30) / std_30)

    ma_90 = float(prices.tail(w90).mean())
    std_90 = float(prices.tail(w90).std(ddof=0)) or max(current_price * 0.02, 1e-9)
    z_score_90 = float((current_price - ma_90) / std_90)

    recent_90 = prices.tail(w90)
    percentile_90 = float((recent_90 <= current_price).mean() * 100.0)

    high_90 = float(recent_90.max())
    low_90 = float(recent_90.min())
    drawdown_90 = float(((current_price - high_90) / high_90) * 100.0) if high_90 > 0 else 0.0
    from_low_90 = float(((current_price - low_90) / low_90) * 100.0) if low_90 > 0 else 0.0

    rsi_14 = _compute_rsi(prices, period=14)

    upper_now = float(df["upper_band"].iloc[-1])
    lower_now = float(df["lower_band"].iloc[-1])
    band_width = max(upper_now - lower_now, 1e-9)
    bollinger_pos = float(np.clip(((current_price - lower_now) / band_width) * 100.0, 0.0, 100.0))

    log_returns = np.log(prices / prices.shift(1)).dropna()
    vol_annual_pct = float(log_returns.std(ddof=0) * np.sqrt(365.0) * 100.0) if len(log_returns) > 2 else 0.0

    mean_vol_30 = float(volumes.tail(w30).replace(0, np.nan).mean() or 0.0)
    vol_ratio_30 = float(volume_24h / mean_vol_30) if mean_vol_30 > 0 and volume_24h > 0 else 1.0

    fg_val = int((fear_greed or {}).get("value") or 50)

    # Determine statistical regime
    if z_score_30 <= -0.85 or rsi_14 <= 38.0 or (pct_7d <= -7.0 and z_score_30 <= -0.35):
        regime = "discount"
    elif z_score_30 >= 0.85 or rsi_14 >= 66.0 or (pct_7d >= 10.0 and z_score_30 >= 0.4):
        regime = "overheated"
    else:
        regime = "neutral"

    # Empirical forward return backtest over historical windows (7d and 14d horizons)
    horizon_short = 7
    horizon_main = 14
    max_start_idx = len(df) - horizon_main - 1

    sample_returns_7d: list[float] = []
    sample_returns_14d: list[float] = []

    if max_start_idx >= 15:
        if regime == "discount":
            for thresh in (-0.9, -0.6, -0.35):
                mask = df["z_30"] <= thresh
                idxs = _non_overlapping_indices(mask, max_start_idx, min_gap=5)
                if len(idxs) >= 4 or thresh == -0.35:
                    break
        elif regime == "overheated":
            for thresh in (0.9, 0.6, 0.35):
                mask = df["z_30"] >= thresh
                idxs = _non_overlapping_indices(mask, max_start_idx, min_gap=5)
                if len(idxs) >= 4 or thresh == 0.35:
                    break
        else:
            mask = (df["z_30"] >= -0.6) & (df["z_30"] <= 0.6)
            idxs = _non_overlapping_indices(mask, max_start_idx, min_gap=6)

        for i in idxs:
            p0 = float(prices.iloc[i])
            p7 = float(prices.iloc[i + horizon_short])
            p14 = float(prices.iloc[i + horizon_main])
            if p0 > 0:
                sample_returns_7d.append(((p7 / p0) - 1.0) * 100.0)
                sample_returns_14d.append(((p14 / p0) - 1.0) * 100.0)

    sample_count = len(sample_returns_14d)
    if sample_count > 0:
        arr14 = np.array(sample_returns_14d, dtype=float)
        arr7 = np.array(sample_returns_7d, dtype=float)
        win_rate_14d = float((arr14 > 0).mean() * 100.0)
        win_rate_7d = float((arr7 > 0).mean() * 100.0)
        pullback_rate_14d = float((arr14 < 0).mean() * 100.0)
        median_14d = float(np.median(arr14))
        median_7d = float(np.median(arr7))
    else:
        win_rate_14d = 50.0
        win_rate_7d = 50.0
        pullback_rate_14d = 50.0
        median_14d = 0.0
        median_7d = 0.0

    # Composite opportunity score (0 - 100) for ranking in the radar
    # Higher score = stronger historical discount + rebound consistency
    discount_component = np.clip((-z_score_30 + 1.5) / 3.0, 0.0, 1.0) * 45.0
    rsi_component = np.clip((65.0 - rsi_14) / 40.0, 0.0, 1.0) * 25.0
    prob_component = (win_rate_14d / 100.0) * 20.0
    fg_component = (np.clip((60.0 - fg_val) / 40.0, 0.0, 1.0) * 10.0) if regime == "discount" else 5.0
    opportunity_score = int(round(np.clip(discount_component + rsi_component + prob_component + fg_component, 5, 97)))

    # Plain-Spanish user-friendly translation
    name = listing_item.get("name", "Activo")
    symbol = listing_item.get("symbol", "")
    pct_vs_ma30 = float(((current_price - ma_30) / ma_30) * 100.0) if ma_30 > 0 else 0.0

    if sample_count >= 7:
        confidence_label = f"Base sólida ({sample_count} casos similares)"
    elif sample_count >= 4:
        confidence_label = f"Base moderada ({sample_count} casos similares)"
    else:
        confidence_label = f"Muestra corta ({sample_count} casos)"

    if regime == "discount":
        badge = "Zona de descuento"
        tone = "positive"
        headline = f"{name} está más barata que su promedio reciente"
        prob_display = round(win_rate_14d)
        wins_out_of_10 = max(1, min(9, round(win_rate_14d / 10)))
        est_move = round(median_14d, 1)
        sign_str = "+" if est_move >= 0 else ""
        action_hint = (
            f"Cotiza {abs(pct_vs_ma30):.1f}% por debajo de su precio habitual del último mes. "
            f"En el histórico reciente, tras caídas parecidas subió en ~{wins_out_of_10} de cada 10 ocasiones "
            f"dentro de las siguientes 2 semanas (estimado: {sign_str}{est_move}%)."
        )
        signal_label = "Posible compra escalonada"
        if sample_count >= 4 and win_rate_14d < 45.0:
            # Cheap, but history says it usually kept falling: don't sell it as a buy.
            badge = "Bajando · sin rebote claro"
            tone = "warning"
            headline = f"{name} está barata, pero en casos parecidos siguió cayendo"
            action_hint = (
                f"Cotiza {abs(pct_vs_ma30):.1f}% por debajo de su precio habitual del último mes, "
                f"pero tras caídas parecidas solo rebotó en ~{wins_out_of_10} de cada 10 ocasiones "
                f"en 2 semanas (mediana: {sign_str}{est_move}%). Mejor esperar a que se estabilice."
            )
            signal_label = "Esperar confirmación"
        probability_title = "Probabilidad histórica de rebote (14d)"
        estimate_title = "Retorno mediano observado"
    elif regime == "overheated":
        badge = "Subida fuerte · Cautela"
        tone = "warning"
        headline = f"{name} subió rápido y está en zona cara"
        prob_display = round(pullback_rate_14d)
        drops_out_of_10 = max(1, min(9, round(pullback_rate_14d / 10)))
        est_move = round(median_14d, 1)
        sign_str = "+" if est_move >= 0 else ""
        action_hint = (
            f"Está {abs(pct_vs_ma30):.1f}% por encima de su promedio del último mes. "
            f"En situaciones similares anteriores, tuvo una pausa o retroceso en ~{drops_out_of_10} de cada 10 veces "
            f"en los siguientes 14 días (variación mediana: {sign_str}{est_move}%)."
        )
        signal_label = "Esperar retroceso o tomar ganancia"
        probability_title = "Probabilidad histórica de pausa/baja (14d)"
        estimate_title = "Variación mediana observada"
    else:
        badge = "Precio estable"
        tone = "neutral"
        headline = f"{name} se mueve dentro de su rango normal"
        prob_display = round(win_rate_14d)
        est_move = round(median_14d, 1)
        sign_str = "+" if est_move >= 0 else ""
        action_hint = (
            f"Su precio está alineado con su promedio de los últimos 30 días ({pct_vs_ma30:+.1f}%). "
            "No muestra una caída extrema ni una subida acelerada en este momento "
            f"(movimiento mediano a 14 días: {sign_str}{est_move}%)."
        )
        signal_label = "Sin urgencia estadística"
        probability_title = "Tendencia histórica positiva (14d)"
        estimate_title = "Variación mediana observada"

    # Chart points (last 45 days for clean mobile readability)
    tail_df = df.tail(45)
    chart_series = []
    for _, row in tail_df.iterrows():
        dt_val = row["dt"]
        date_str = dt_val.strftime("%Y-%m-%d") if pd.notna(dt_val) else str(row["timestamp"])[:10]
        p_val = float(row["price"])
        ma_val = float(row["ma_20"])
        up_val = float(row["upper_band"])
        lo_val = float(row["lower_band"])
        prec = 4 if p_val < 5 else 2
        chart_series.append(
            {
                "date": date_str,
                "price": round(p_val, prec),
                "ma_20": round(ma_val, prec),
                "upper_band": round(up_val, prec),
                "lower_band": round(lo_val, prec),
            }
        )

    return {
        "id": listing_item.get("id"),
        "name": name,
        "symbol": symbol,
        "slug": listing_item.get("slug"),
        "cmc_rank": listing_item.get("cmc_rank"),
        "price": current_price,
        "volume_24h": volume_24h,
        "market_cap": market_cap,
        "percent_change_1h": round(pct_1h, 2),
        "percent_change_24h": round(pct_24h, 2),
        "percent_change_7d": round(pct_7d, 2),
        "percent_change_30d": round(pct_30d, 2),
        "regime": regime,
        "opportunity_score": opportunity_score,
        "simple": {
            "badge": badge,
            "tone": tone,
            "headline": headline,
            "signal_label": signal_label,
            "action_hint": action_hint,
            "probability_title": probability_title,
            "probability_pct": prob_display,
            "estimate_title": estimate_title,
            "estimated_move_pct": round(median_14d, 1),
            "confidence_label": confidence_label,
            "pct_vs_month_avg": round(pct_vs_ma30, 2),
            "disclaimer": "Cálculo estadístico sobre histórico de CoinMarketCap. No es asesoría financiera.",
        },
        "technical": {
            "z_score_30d": round(z_score_30, 2),
            "z_score_90d": round(z_score_90, 2),
            "percentile_90d": round(percentile_90, 1),
            "rsi_14": round(rsi_14, 1),
            "bollinger_pos_pct": round(bollinger_pos, 1),
            "ma_30": round(ma_30, 4 if ma_30 < 5 else 2),
            "ma_90": round(ma_90, 4 if ma_90 < 5 else 2),
            "high_90d": round(high_90, 4 if high_90 < 5 else 2),
            "low_90d": round(low_90, 4 if low_90 < 5 else 2),
            "drawdown_from_90d_high_pct": round(drawdown_90, 2),
            "from_90d_low_pct": round(from_low_90, 2),
            "volatility_annualized_pct": round(vol_annual_pct, 1),
            "volume_ratio_30d": round(vol_ratio_30, 2),
            "sample_events": sample_count,
            "win_rate_7d_pct": round(win_rate_7d, 1),
            "win_rate_14d_pct": round(win_rate_14d, 1),
            "median_return_7d_pct": round(median_7d, 2),
            "median_return_14d_pct": round(median_14d, 2),
            "fear_greed_value": fg_val,
        },
        "chart_series": chart_series,
    }


def simulate_signal_strategy(
    quotes: list[dict[str, Any]],
    current_price: float = 0.0,
    fee_pct: float = 0.3,
    buy_z: float = -1.0,
    sell_z: float = 0.5,
    warmup: int = 30,
) -> dict[str, Any]:
    """Paper-trade the signal on real history, per $1 invested (the UI scales by the chosen amount).

    Rule, kept deliberately simple so a user can follow it:
      buy when the price is cheap vs. its last 30 days (z-score <= buy_z),
      sell when it is back above its average (z-score >= sell_z).
    Compared with buying on the same first day and holding. Each trade pays `fee_pct`.
    """
    prices = []
    dates = []
    for q in quotes:
        p = ((q.get("quote") or {}).get("USD") or {}).get("price")
        if p is not None and float(p) > 0:
            prices.append(float(p))
            dates.append(str(q.get("timestamp") or "")[:10])
    if current_price > 0 and prices:
        prices[-1] = current_price
    if len(prices) < warmup + 10:
        return {"available": False}

    s = pd.Series(prices, dtype=float)
    ma = s.rolling(warmup, min_periods=warmup).mean()
    sd = s.rolling(warmup, min_periods=warmup).std(ddof=0).replace(0, np.nan)
    z = ((s - ma) / sd).fillna(0.0)

    fee = fee_pct / 100.0
    cash, units = 1.0, 0.0
    start = warmup
    hold_units = (1.0 - fee) / prices[start]
    trades: list[dict[str, Any]] = []
    strat_curve: list[float] = []
    hold_curve: list[float] = []
    entry_price = 0.0

    for i in range(start, len(prices)):
        price = prices[i]
        if units == 0.0 and z.iloc[i] <= buy_z:
            units = cash * (1.0 - fee) / price
            cash = 0.0
            entry_price = price
            trades.append({"type": "buy", "date": dates[i], "price": price, "idx": i - start})
        elif units > 0.0 and z.iloc[i] >= sell_z:
            cash = units * price * (1.0 - fee)
            units = 0.0
            trades.append(
                {
                    "type": "sell",
                    "date": dates[i],
                    "price": price,
                    "idx": i - start,
                    "result_pct": round((price / entry_price - 1.0) * 100.0, 2),
                }
            )
        strat_curve.append(cash + units * price)
        hold_curve.append(hold_units * price)

    sells = [t for t in trades if t["type"] == "sell"]
    step = max(1, len(strat_curve) // 60)  # keep the payload light for mobile
    return {
        "available": True,
        "days": len(strat_curve),
        "start_date": dates[start],
        "rule": {"buy_z": buy_z, "sell_z": sell_z, "fee_pct": fee_pct},
        "strategy_final": round(strat_curve[-1], 6),
        "hold_final": round(hold_curve[-1], 6),
        "in_position": units > 0.0,
        "trades": trades[-12:],
        "trade_count": len(trades),
        "wins": sum(1 for t in sells if t["result_pct"] > 0),
        "closed": len(sells),
        "curve_strategy": [round(v, 5) for v in strat_curve[::step]] + [round(strat_curve[-1], 5)],
        "curve_hold": [round(v, 5) for v in hold_curve[::step]] + [round(hold_curve[-1], 5)],
    }
