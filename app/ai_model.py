"""Vela AI: a small, explainable model trained on 12 months of real CoinMarketCap prices.

What it predicts: the probability that a coin's price is higher 14 days from now.

How it is kept honest:
  * every feature at day t uses only prices up to day t (no look-ahead);
  * walk-forward split: train on the first ~70% of dates, test on the rest, with a 14-day purge
    gap so training labels never peek into the test period;
  * the "autopilot" paper-trades only the test period the model never saw, with fees,
    and is compared with simply buying and holding the same coins.

Logistic regression is used on purpose: each prediction decomposes into per-feature
contributions, so the app can say *why* in plain words.
"""

import json
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import numpy as np
import pandas as pd

from app.snapshot import SNAPSHOT_PATH

TRAINING_PATH = SNAPSHOT_PATH.parent / "training_history.json"
HORIZON = 14  # days ahead we try to predict
WARMUP = 90  # days of history a feature row needs
TRAIN_SHARE = 0.70
BUY_TH = 0.55  # probability needed to buy
AVOID_TH = 0.45  # below this, the model says avoid
FEE = 0.003  # per trade, both ways
REBALANCE_EVERY = 7  # days between autopilot decisions
RETRAIN_EVERY = 7  # days between model refits
MAX_HOLDINGS = 5
RIDGE = 1.0

FEATURES = ["z30", "z90", "rsi", "pct90", "ret1", "ret7", "ret30", "vol30", "dd90", "volratio", "btc7", "btc30"]


# --------------------------------------------------------------------------- features
def _rsi(prices: pd.Series, period: int = 14) -> pd.Series:
    delta = prices.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    loss = (-delta).clip(lower=0).ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(50.0)


def build_features(prices: pd.Series, volumes: pd.Series, btc: pd.Series) -> pd.DataFrame:
    """Feature matrix indexed like `prices`. Row t only uses data up to t."""
    p = prices.astype(float)
    logret = np.log(p / p.shift(1))
    ma30, sd30 = p.rolling(30).mean(), p.rolling(30).std(ddof=0)
    ma90, sd90 = p.rolling(90).mean(), p.rolling(90).std(ddof=0)
    vol = volumes.astype(float).replace(0, np.nan)
    b = btc.reindex(p.index).astype(float).ffill()
    return pd.DataFrame(
        {
            "z30": (p - ma30) / sd30.replace(0, np.nan),
            "z90": (p - ma90) / sd90.replace(0, np.nan),
            "rsi": _rsi(p),
            "pct90": p.rolling(90).apply(lambda w: (w <= w[-1]).mean(), raw=True),
            "ret1": p.pct_change(1),
            "ret7": p.pct_change(7),
            "ret30": p.pct_change(30),
            "vol30": logret.rolling(30).std(ddof=0) * np.sqrt(365),
            "dd90": p / p.rolling(90).max() - 1,
            "volratio": np.log(vol / vol.rolling(30).mean()),
            "btc7": b.pct_change(7),
            "btc30": b.pct_change(30),
        },
        index=p.index,
    )


# --------------------------------------------------------------------------- model
@dataclass
class LogisticModel:
    mean: np.ndarray
    std: np.ndarray
    coef: np.ndarray
    intercept: float

    def standardize(self, x: np.ndarray) -> np.ndarray:
        return (x - self.mean) / self.std

    def proba(self, x: np.ndarray) -> np.ndarray:
        z = self.standardize(x) @ self.coef + self.intercept
        return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def fit_logistic(x: np.ndarray, y: np.ndarray, ridge: float = RIDGE, iters: int = 50) -> LogisticModel:
    """L2-regularized logistic regression by Newton's method (IRLS)."""
    mean, std = x.mean(axis=0), x.std(axis=0)
    std[std == 0] = 1.0
    xs = np.column_stack([np.ones(len(x)), (x - mean) / std])
    w = np.zeros(xs.shape[1])
    penalty = np.eye(xs.shape[1]) * ridge
    penalty[0, 0] = 0.0  # don't shrink the intercept
    for _ in range(iters):
        p = 1.0 / (1.0 + np.exp(-np.clip(xs @ w, -30, 30)))
        grad = xs.T @ (p - y) + penalty @ w
        hess = (xs * (p * (1 - p))[:, None]).T @ xs + penalty
        step = np.linalg.solve(hess, grad)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    return LogisticModel(mean=mean, std=std, coef=w[1:], intercept=float(w[0]))


def _auc(y: np.ndarray, score: np.ndarray) -> float:
    pos, neg = score[y == 1], score[y == 0]
    if not len(pos) or not len(neg):
        return 0.5
    ranks = pd.Series(np.concatenate([pos, neg])).rank().to_numpy()
    return float((ranks[: len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


# --------------------------------------------------------------------------- data
@dataclass
class Panel:
    prices: pd.DataFrame  # dates x coins
    volumes: pd.DataFrame
    names: dict[str, dict[str, str]]
    features: dict[str, pd.DataFrame] = field(default_factory=dict)


def load_panel(path=TRAINING_PATH) -> Panel | None:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    prices, volumes, names = {}, {}, {}
    for cid, c in (raw.get("coins") or {}).items():
        idx = pd.to_datetime(c["dates"])
        prices[cid] = pd.Series(c["prices"], index=idx)
        volumes[cid] = pd.Series(c["volumes"], index=idx)
        names[cid] = {"symbol": c["symbol"], "name": c["name"]}
    if "1" not in prices:
        return None
    panel = Panel(pd.DataFrame(prices).sort_index(), pd.DataFrame(volumes).sort_index(), names)
    btc = panel.prices["1"]
    for cid in panel.prices.columns:
        panel.features[cid] = build_features(panel.prices[cid], panel.volumes[cid], btc)
    return panel


def _labelled_rows(panel: Panel) -> pd.DataFrame:
    rows = []
    for cid, feats in panel.features.items():
        p = panel.prices[cid]
        fwd = p.shift(-HORIZON) / p - 1
        df = feats.copy()
        df["coin"], df["fwd"], df["date"] = cid, fwd, df.index
        rows.append(df)
    data = pd.concat(rows, ignore_index=True)
    data = data.replace([np.inf, -np.inf], np.nan).dropna(subset=[*FEATURES, "fwd"])
    data["y"] = (data["fwd"] > 0).astype(float)
    return data


# --------------------------------------------------------------------------- training + evaluation
def walk_forward(data: pd.DataFrame, start: np.datetime64) -> pd.DataFrame:
    """Out-of-sample predictions from `start` on, retraining every week.

    Each weekly model only sees rows whose 14-day outcome was already known on that day
    (date < day - HORIZON), so no prediction ever uses information from its own future.
    """
    days = np.sort(data.loc[data["date"] >= start, "date"].unique())
    out = []
    model = None
    for i, day in enumerate(days):
        if i % RETRAIN_EVERY == 0:
            known = data[data["date"] < day - np.timedelta64(HORIZON, "D")]
            model = fit_logistic(known[FEATURES].to_numpy(), known["y"].to_numpy())
        today = data[data["date"] == day]
        out.append(today.assign(p=model.proba(today[FEATURES].to_numpy())))
    return pd.concat(out, ignore_index=True)


@lru_cache(maxsize=1)
def trained() -> dict[str, Any] | None:
    """Walk-forward evaluation + paper trading on unseen weeks, then a final fit on everything."""
    panel = load_panel()
    if panel is None:
        return None
    data = _labelled_rows(panel)
    dates = np.sort(data["date"].unique())
    start = dates[int(len(dates) * TRAIN_SHARE)]

    preds = walk_forward(data, start)
    y, p = preds["y"].to_numpy(), preds["p"].to_numpy()
    base = float(y.mean())
    evaluation = {
        "method": f"walk-forward, retrained every {RETRAIN_EVERY} days",
        "train_rows_initial": int((data["date"] < start - np.timedelta64(HORIZON, "D")).sum()),
        "test_rows": len(preds),
        "coins": len(panel.prices.columns),
        "data_from": str(pd.Timestamp(dates[0]).date()),
        "test_from": str(pd.Timestamp(preds["date"].min()).date()),
        "test_to": str(pd.Timestamp(preds["date"].max()).date()),
        "accuracy": float(((p >= 0.5) == (y == 1)).mean()),
        "base_rate_up": base,
        "naive_accuracy": max(base, 1 - base),
        "auc": _auc(y, p),
        "buy_signals": int((p >= BUY_TH).sum()),
        "buy_hit_rate": float(y[p >= BUY_TH].mean()) if (p >= BUY_TH).any() else None,
    }

    # Scores for every day in the unseen period (including the last 14 days, whose outcome
    # is not known yet but which the autopilot can still trade on).
    scores = _walk_forward_scores(panel, data, start)
    autopilot = paper_trade(panel, scores, start=pd.Timestamp(start))
    final = fit_logistic(data[FEATURES].to_numpy(), data["y"].to_numpy())
    return {"panel": panel, "model": final, "evaluation": evaluation, "autopilot": autopilot}


def _walk_forward_scores(
    panel: Panel, data: pd.DataFrame, start: np.datetime64
) -> dict[pd.Timestamp, dict[str, float]]:
    days = panel.prices.index[panel.prices.index >= pd.Timestamp(start)]
    scores: dict[pd.Timestamp, dict[str, float]] = {}
    model = None
    for i, day in enumerate(days):
        if i % RETRAIN_EVERY == 0:
            known = data[data["date"] < np.datetime64(day) - np.timedelta64(HORIZON, "D")]
            model = fit_logistic(known[FEATURES].to_numpy(), known["y"].to_numpy())
        today = {}
        for cid, feats in panel.features.items():
            if day in feats.index:
                row = feats.loc[day, FEATURES].to_numpy(dtype=float)
                if np.isfinite(row).all():
                    today[cid] = float(model.proba(row[None, :])[0])
        scores[day] = today
    return scores


def paper_trade(
    panel: Panel, scores: dict[pd.Timestamp, dict[str, float]], start: pd.Timestamp, capital: float = 1000.0
) -> dict[str, Any]:
    """Weekly: hold up to 5 coins the model rates >= BUY_TH, equal weight, fees on every trade."""
    prices = panel.prices
    days = prices.index[prices.index >= start]
    if len(days) < 10:
        return {"available": False}
    rets = prices.pct_change().fillna(0.0)

    value, hold_value = capital, capital
    weights: dict[str, float] = {}
    equity, hold_curve, trades, exposure = [], [], [], []
    hold_w = {c: 1.0 / prices.shape[1] for c in prices.columns}

    for i, day in enumerate(days):
        if i > 0:  # apply today's move to yesterday's positions
            value *= 1 + sum(w * rets.at[day, c] for c, w in weights.items())
            hold_value *= 1 + sum(w * rets.at[day, c] for c, w in hold_w.items())
        if i % REBALANCE_EVERY == 0:
            today = scores.get(day, {})
            picks = sorted((c for c, sc in today.items() if sc >= BUY_TH), key=lambda c: -today[c])[:MAX_HOLDINGS]
            target = {c: 1.0 / len(picks) for c in picks} if picks else {}
            turnover = sum(abs(target.get(c, 0) - weights.get(c, 0)) for c in set(target) | set(weights))
            value *= 1 - FEE * turnover
            for c in sorted(set(weights) - set(target)):
                trades.append({"date": str(day.date()), "type": "sell", "coin": panel.names[c]["symbol"], "id": int(c)})
            for c in sorted(set(target) - set(weights)):
                trades.append(
                    {
                        "date": str(day.date()),
                        "type": "buy",
                        "coin": panel.names[c]["symbol"],
                        "id": int(c),
                        "p": round(today[c], 3),
                    }
                )
            weights = target
            exposure.append(len(picks))
        equity.append(round(value, 2))
        hold_curve.append(round(hold_value, 2))

    return {
        "available": True,
        "capital": capital,
        "start": str(days[0].date()),
        "end": str(days[-1].date()),
        "final": round(value, 2),
        "hold_final": round(hold_value, 2),
        "equity": equity,
        "hold": hold_curve,
        "dates": [str(d.date()) for d in days],
        "trades": trades,
        "holding_now": [{"symbol": panel.names[c]["symbol"], "id": int(c)} for c in weights],
        "weeks": len(exposure),
        "weeks_in_cash": sum(1 for n in exposure if n == 0),
        "holdings_per_week": exposure,
        "rules": {"buy_threshold": BUY_TH, "max_holdings": MAX_HOLDINGS, "rebalance_days": REBALANCE_EVERY, "fee": FEE},
    }


# --------------------------------------------------------------------------- predictions for today
def _reasons(model: LogisticModel, x: np.ndarray) -> list[dict[str, Any]]:
    contrib = model.standardize(x) * model.coef
    order = np.argsort(-np.abs(contrib))[:3]
    out = []
    for i in order:
        name, val = FEATURES[i], float(x[i])
        out.append({"feature": name, "text": _phrase(name, val), "effect": "up" if contrib[i] > 0 else "down"})
    return out


def _pct(v: float) -> str:
    return f"{v * 100:+.0f}%".replace("-", "−")


def _phrase(name: str, v: float) -> str:
    return {
        "z30": "Lejos de su promedio del mes" if abs(v) > 1 else "Cerca de su promedio del mes",
        "z90": "Lejos de su promedio de 3 meses" if abs(v) > 1 else "Cerca de su promedio de 3 meses",
        "rsi": f"RSI {v:.0f}" + (" (sobrevendida)" if v < 30 else " (sobrecomprada)" if v > 70 else ""),
        "pct90": f"En el {v * 100:.0f}% de su rango de 90 días",
        "ret1": f"Ayer {_pct(v)}",
        "ret7": f"Última semana {_pct(v)}",
        "ret30": f"Último mes {_pct(v)}",
        "vol30": "Volatilidad alta" if v > 0.9 else "Volatilidad baja" if v < 0.4 else "Volatilidad normal",
        "dd90": f"{_pct(v)} desde su máximo",
        "volratio": f"Volumen {np.exp(v):.1f}× su media",
        "btc7": f"Bitcoin en la semana {_pct(v)}",
        "btc30": f"Bitcoin en el mes {_pct(v)}",
    }[name]


def _action(p: float) -> str:
    return "buy" if p >= BUY_TH else "avoid" if p <= AVOID_TH else "wait"


def predict(quotes: list[dict[str, Any]], btc_quotes: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Today's signal for one coin, from its own daily history and Bitcoin's."""
    state = trained()
    if state is None:
        return None

    def series(qs: list[dict[str, Any]]) -> tuple[pd.Series, pd.Series]:
        idx, px, vol = [], [], []
        for q in qs:
            usd = (q.get("quote") or {}).get("USD") or {}
            if usd.get("price"):
                idx.append(pd.Timestamp(str(q.get("timestamp"))[:10]))
                px.append(float(usd["price"]))
                vol.append(float(usd.get("volume_24h") or usd.get("volume") or 0.0))
        s = pd.Series(px, index=idx)
        v = pd.Series(vol, index=idx)
        keep = ~s.index.duplicated(keep="last")
        return s[keep], v[keep]

    p, v = series(quotes)
    btc, _ = series(btc_quotes)
    if len(p) < WARMUP + 2 or len(btc) < 31:
        return None
    feats = build_features(p, v, btc).replace([np.inf, -np.inf], np.nan)
    if "volratio" in feats and not np.isfinite(feats["volratio"].iloc[-1]):
        feats.loc[feats.index[-1], "volratio"] = 0.0  # missing volume today: assume average
    x = feats[FEATURES].iloc[-1].to_numpy(dtype=float)
    if not np.isfinite(x).all():
        return None
    model: LogisticModel = state["model"]
    prob = float(model.proba(x[None, :])[0])
    return {"probability": round(prob, 3), "action": _action(prob), "reasons": _reasons(model, x)}


def model_card() -> dict[str, Any] | None:
    state = trained()
    if state is None:
        return None
    model: LogisticModel = state["model"]
    weights = sorted(
        ({"feature": f, "weight": round(float(w), 3)} for f, w in zip(FEATURES, model.coef, strict=True)),
        key=lambda d: -abs(d["weight"]),
    )
    return {
        "evaluation": state["evaluation"],
        "autopilot": state["autopilot"],
        "weights": weights,
        "horizon_days": HORIZON,
        "thresholds": {"buy": BUY_TH, "avoid": AVOID_TH},
    }
