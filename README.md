<div align="center">

<img src="static/assets/logo.svg" width="72" alt="Vela logo" />

# Vela

**Is this crypto cheap or expensive — compared with its own history?**

A mobile-first app that turns CoinMarketCap data into one picture per coin, shows what happened the other times it looked like this, asks a model that retrains every week on a year of real prices, and tells you where it trades on-chain.

[![Live demo](https://img.shields.io/badge/live%20demo-vela--3eo9.onrender.com-17202B?style=flat-square)](https://vela-3eo9.onrender.com)
[![CI](https://github.com/nadevrix/vela-cmc/actions/workflows/ci.yml/badge.svg)](https://github.com/nadevrix/vela-cmc/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-1F7A6D?style=flat-square)
![Powered by CoinMarketCap API](https://img.shields.io/badge/data-CoinMarketCap%20API-F5B43C?style=flat-square)
[![License: MIT](https://img.shields.io/badge/license-MIT-8C98A6?style=flat-square)](LICENSE)

Built for **[Build with CMC: API Hackathon — Round 2](https://dorahacks.io/hackathon/coinmarketcap-api-202611/detail)** · Track: **Markets and Trading Tools**

[Español](README.es.md) · [API evidence](docs/API_EVIDENCE.md) · [Live app](https://vela-3eo9.onrender.com)

</div>

<p align="center">
  <img src="docs/screenshots/00-desktop.png" width="820" alt="Vela on desktop: coin list with candles and the detail panel" />
</p>

<p align="center">
  <img src="docs/screenshots/01-home.png" width="200" alt="Home: market mood and one candle per coin" />
  <img src="docs/screenshots/02-verdict.png" width="200" alt="Is it cheap? Verdict, 90-day range and price chart" />
  <img src="docs/screenshots/04-history.png" width="200" alt="What happened before: one dot per similar past moment" />
  <img src="docs/screenshots/05-markets.png" width="200" alt="Simulator result and on-chain markets" />
</p>

---

## The idea

Most people look at a price and ask one question: *is now a good moment?* Charts and indicators answer it in a language most people don't speak.

Vela answers it with a **candle**. Each coin is drawn as one: the height of the wax is where today's price sits inside its own 90-day range. **Short candle = cheap, tall candle = expensive.** Tap it, and Vela walks you through five questions:

| | Question | What you see | Built from |
|---|---|---|---|
| 1 | **Is it cheap?** | A one-word verdict, distance from the monthly average, 90-day range bar, touch-to-read chart | `quotes/historical` + `listings/latest` |
| 2 | **What happened before?** | "7 of 10 went up" — one dot per similar moment in the last 6 months, filled if the price was higher two weeks later | pandas/NumPy backtest on 180 days |
| 3 | **What does the AI say?** | Buy / Wait / Avoid, a probability ring and the three reasons behind it | Model trained on 12 months of `quotes/historical` |
| 4 | **Try it with play money** | Slide an amount; compare *following the candle* vs. *buy and wait*, with fees, on real prices | Paper-trading simulator |
| 5 | **Where does it trade?** | Real on-chain pairs with exchange and network logos, price vs. CMC, link to CMC DexScan | `/v4/dex/spot-pairs/latest` + `/v2/cryptocurrency/info` |

Plus:

- **Piloto IA (AI autopilot).** A virtual $1,000 portfolio that the model manages on its own, week by week, on weeks it had never seen. Details [below](#vela-ai-a-model-that-retrains-every-week).
- **Desktop and phone.** Side-by-side list and detail on a laptop, a full-screen app on a phone.
- **Easy / Technical toggle.** The same data as words and dots, or as Z-score, RSI, percentile, Bollinger position, volatility and sample size.
- **Phone alerts.** A background monitor checks the market and pushes alerts through [ntfy](https://ntfy.sh), Telegram or the browser, with a cooldown so the same alert doesn't repeat.
- **API view.** Every CoinMarketCap call the app made, its parameters, credits spent and the raw JSON, for anyone who wants to check the numbers.
- **Installable PWA.** "Add to Home Screen" gives a full-screen app with its own icon.

<p align="center">
  <img src="docs/screenshots/03-simulator.png" width="200" alt="Simulator: follow the candle vs. buy and wait" />
  <img src="docs/screenshots/06-alerts.png" width="200" alt="Alerts: phone preview and ntfy setup" />
  <img src="docs/screenshots/07-api.png" width="200" alt="API view: every CoinMarketCap call with credits and JSON" />
</p>

## Vela AI: a model that retrains every week

<p align="center">
  <img src="docs/screenshots/10-ai-desktop.png" width="820" alt="Piloto IA: virtual portfolio vs. buy and hold, today's ranking and the model's report card" />
</p>

**What it learns.** The probability that a coin is higher 14 days from now. It uses 12 inputs, each computed only from prices up to that day: 30- and 90-day z-scores, RSI, 90-day percentile, 1/7/30-day returns, volatility, drawdown, volume vs. its average, and Bitcoin's 7- and 30-day moves as the market factor.

**Data.** 12 months of daily prices for 25 coins from `/v3/cryptocurrency/quotes/historical`, the maximum the Startup plan allows. That is about 6,000 labelled examples.

**Model.** L2-regularised logistic regression, written in NumPy. It was chosen because it is explainable: every prediction breaks down into per-input contributions, which is where the app's "3 reasons" come from.

**Validation, without peeking.** Walk-forward: the model is refit every 7 days using only rows whose 14-day outcome was already known. A test proves that changing future prices never changes past inputs. The last ~30 % of the year, Sep 7 to Dec 8 2026, is never used for training before it is predicted.

**Results on those unseen weeks** (shown in the app as the AI's *report card*):

| | Result |
|---|---|
| Piloto IA, $1,000 virtual, ≤ 5 coins, weekly, 0.3 % fees | **$845** (−15.5 %) |
| Buy and hold the same 25 coins | **$692** (−30.8 %) |
| Direction accuracy | 49 % (always saying "down" scored 73 % in this falling market) |
| AUC | 0.36 → shown to users as **low confidence** |

**What that means.** The model does *not* pick winners better than chance in this market, and the app says so. Its value came from somewhere else. As each weekly refit absorbed the September–October losses, its probabilities fell below the buy threshold, and **from Oct 26 it held cash**, sitting out November's drop. That is "learning from the market" you can see in the chart, with an honest limit next to it.

**What we tried and did not keep.** A cross-sectional variant (predict which coin beats the median) scored AUC 0.44, no better. We stopped there rather than tuning on the test period, which would have produced a nicer number that meant nothing.

## Honest by design

A tool that hints at buying has to be careful about what it claims. These rules are enforced in code:

- **No fake data in live mode.** If CMC refuses a call (for example after the hackathon key drops back to the Basic plan), Vela uses a **dated snapshot of real CMC responses** (`snapshot/`, taken with `scripts/take_snapshot.py`) and labels it with its date. Demo data is only used when no API key is configured at all.
- **A discount is not automatically an opportunity.** If a coin is cheap but similar past moments mostly kept falling (< 45 % rebound with ≥ 4 cases), it is labelled *Falling*, not *Cheap*, and ranked below real opportunities.
- **Small samples are flagged.** Every probability shows how many past cases it is based on.
- **Stablecoins are excluded.** A "rally" in USDT is noise, not a signal.
- **The simulator shows when the signal loses.** At the time of writing, buy-and-wait beat the rule for BTC, SOL and ZEC over the last six months, and the app says exactly that.

### Why Vela doesn't trade for you

The simulator exists to answer that question with data. Automating trades with someone's money needs an edge that is proven out of sample, plus custody, security and regulation. The responsible path, and the roadmap below, is to validate the rule first and only then offer a **non-custodial** bot that trades in the user's own exchange account through a key without withdrawal rights.

## CoinMarketCap API usage

| Endpoint | Used for | Startup plan |
|---|---|:---:|
| `GET /v1/cryptocurrency/listings/latest` | Prices, rank, % change, tags (to drop stablecoins) | ✅ |
| `GET /v3/cryptocurrency/quotes/historical` | 180 days → statistics and simulator; 12 months → training Vela AI | ✅ |
| `GET /v4/dex/spot-pairs/latest` | Where it trades: on-chain pairs, liquidity, volume | ✅ |
| `GET /v2/cryptocurrency/info` | Logo, links and **contract addresses per chain** | ✅ |
| `GET /v3/fear-and-greed/latest` | Market mood gauge | ✅ |
| `GET /v2/cryptocurrency/quotes/latest` · `GET /v1/cryptocurrency/map` | Search beyond the top 50 | ✅ |
| `GET /v2/cryptocurrency/market-pairs/latest` | Centralized exchanges with `market_url` (used when the plan allows it) | ❌ fallback to DEX API |
| `GET /v1/cryptocurrency/trending/gainers-losers` | Daily movers (falls back to sorting listings) | ❌ fallback |

**Evidence of real calls** (request + real response): [`docs/API_EVIDENCE.md`](docs/API_EVIDENCE.md). The in-app *Data* tab shows the same thing live.

### What the API made possible

- **180 days of daily history for 2 credits.** That turns a generic indicator into a per-coin backtest: *what happened the other times it was this cheap?* A full year for 25 coins (≈100 credits) was enough to train and honestly evaluate a model.
- **DEX API + contract addresses from `info`.** Together they answer "where can I buy it?" with real on-chain liquidity, even without access to `market-pairs`.
- **`status.credit_count` on every response** made the credit-aware cache and the API view straightforward to build.

### Where it got in the way

- `market-pairs/latest` and `trending/gainers-losers` return `1006` on the Startup plan. "Where to buy" was the core feature and had to be rebuilt on the DEX API.
- `/v4/dex/spot-pairs/latest` requires a `dex_slug` as well as `network_slug`. There is no "all pairs for this token on any DEX", so it takes one request per DEX, and `limit` appears to be ignored (100 pairs always come back).
- `/v4/dex/networks/list`, `/v4/dex/listings/quotes` and `/v4/dex/listings/info` returned `500` during development, so valid network and DEX slugs had to be found by trial. BSC returned "network is not supported".
- The shape of `data` in historical quotes varies (keyed by id, list, or flat). The client normalizes all three.

## How it works

```mermaid
flowchart LR
    subgraph Phone["Phone · PWA"]
        UI["Vanilla JS UI<br/>candles · charts · simulator"]
    end
    subgraph Server["FastAPI server"]
        API["REST API<br/>/api/radar · /api/asset · /api/alerts"]
        STATS["Stats engine<br/>pandas + NumPy"]
        SIM["Paper-trading<br/>simulator"]
        MON["Background<br/>alert monitor"]
        CACHE[("TTL cache<br/>memory + disk")]
    end
    CMC["CoinMarketCap API<br/>v1 · v2 · v3 · v4 DEX"]
    PUSH["ntfy · Telegram"]

    UI <--> API
    API --> STATS & SIM
    MON --> STATS
    API & MON --> CACHE <--> CMC
    MON --> PUSH
```

The server caches every CMC response by TTL (listings 2 min, history 1 h, markets 5 min, info 24 h). **The credit cost doesn't grow with the number of users:** ten people or ten thousand see the same cached data.

### The statistics

All in [`app/stats_engine.py`](app/stats_engine.py):

1. **Where is it now?** 30- and 90-day z-scores, 90-day percentile (the candle height), RSI-14, Bollinger position, drawdown from the 90-day high and annualized volatility.
2. **Regime.** *Cheap* if `z30 ≤ −0.85`, or `RSI ≤ 38`, or a 7-day drop over 7 % with `z30 ≤ −0.35`. *Expensive* mirrors those thresholds. Anything else is *normal*.
3. **Backtest.** Find past days in the same regime (relaxing the z-threshold until there are at least 4 cases, with a 5-day minimum gap so one dip isn't counted many times), then measure the 7- and 14-day forward returns. Output: hit rate, median move and sample size.
4. **Simulator.** Buy when `z30 ≤ −1`, sell when `z30 ≥ +0.5`, 0.3 % fee per trade, compared with buying on the same first day and holding. Computed per $1, so the amount slider rescales it instantly without another request.

## Run it locally

Requires Python 3.11+.

```bash
git clone https://github.com/nadevrix/vela-cmc.git && cd vela-cmc
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # add your CMC_PRO_API_KEY (optional)
uvicorn app.main:app --reload
```

Open http://localhost:8000. Without an API key Vela starts in **demo mode** with sample data, so the whole UI can be explored offline. On a phone on the same Wi-Fi, open `http://<your-ip>:8000` and use *Add to Home Screen*.

### Configuration

| Variable | Default | Description |
|---|---|---|
| `CMC_PRO_API_KEY` | — | CoinMarketCap Pro API key. Empty = demo mode. |
| `ALERT_INTERVAL_MINUTES` | `0` | Minutes between background market checks (`0` = off). |
| `ALERT_COOLDOWN_HOURS` | `6` | Hours before the same coin can trigger the same alert again. |
| `NTFY_TOPIC` | — | ntfy.sh topic for phone push (also settable in the app). |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | — | Optional Telegram delivery. |
| `CACHE_TTL_*_SECONDS` | see [`.env.example`](.env.example) | Cache lifetimes per data type. |

### Tests and lint

```bash
python -m unittest -v        # offline: forces demo mode, never spends CMC credits
ruff check app tests && ruff format --check app tests
```

The 21 tests cover the API routes, both statistical layers, the AI (inputs never look ahead, the model learns a known signal, the report card is out of sample), the simulator, the snapshot fallback (and that it holds no secrets), CMC response-shape parsing and alert cooldowns. CI runs lint and tests on every push.

**Lighthouse** (mobile and desktop): 100 in Accessibility, Best Practices and SEO, with no layout shift. Rows are real buttons, the text meets WCAG AA contrast, and the app respects `prefers-reduced-motion`.

## Deploy

The repo ships a [`render.yaml`](render.yaml) Blueprint: **New → Blueprint** on [Render](https://render.com), pick the repo and set `CMC_PRO_API_KEY` in the dashboard. Every push to `main` redeploys.

On the free plan the service sleeps after 15 idle minutes. The first request then takes ~30–60 s, and the alert monitor pauses while it sleeps.

**Running cost.** With the cache, the base load for the top 50 coins is about 15k credits/month, plus 20k–150k for on-demand DEX lookups. That fits CMC's Builder plan (~$29/mo) and a small instance (~$7/mo), whatever the number of users.

## Project structure

```
app/
  main.py           FastAPI routes, alert monitor, "where to buy" router
  ai_model.py       Vela AI: features, logistic regression, walk-forward evaluation, autopilot
  cmc_client.py     CMC client: TTL cache, plan-aware fallbacks, call log, DEX lookups
  snapshot.py       Dated snapshot of real CMC data used when the plan refuses a call
  stats_engine.py   Indicators, regime, backtest, plain-language copy, simulator
  notifier.py       Alert rules, cooldown, ntfy / Telegram delivery
  cache.py          Memory + disk JSON cache
  config.py         Settings from environment / .env
  preview_data.py   Demo dataset (used only without an API key)
scripts/            take_snapshot.py, build_training_set.py (run while the key has Startup access)
snapshot/           cmc_snapshot.json (fallback data), training_history.json (12 months for the model)
static/             PWA: index.html, app.js, styles.css, service worker, icons
tests/              API, statistics, AI (no look-ahead), simulator and fallback tests
docs/               API evidence and screenshots
```

## Known limitations

- **Single-user demo.** Alert settings are global and the API has no authentication. Fine for a demo, not for a multi-user product.
- **Six months of history.** The backtests rest on 4–17 similar cases per coin. Treat them as context, not prediction; the UI says so.
- **DEX coverage** is Ethereum, Solana and Base, the networks verified on the Startup plan.

## Roadmap

- [ ] Accounts with per-user watchlists and alert rules
- [ ] Longer history (Professional plan) and more inputs (funding, on-chain flows) for Vela AI
- [ ] Stop-loss and position sizing in the simulator
- [ ] Live, persistent Piloto IA portfolio per user
- [ ] Non-custodial auto-trading (user's own exchange key, trade-only), **only if** Vela AI shows an out-of-sample edge
- [ ] Native Android wrapper (Trusted Web Activity)

## License

[MIT](LICENSE). Market data © CoinMarketCap.

> **Disclaimer:** Vela is an educational tool. It runs statistics on CoinMarketCap's historical data and is not financial advice.
