"""Preview dataset mirroring CoinMarketCap Pro API schemas when CMC_PRO_API_KEY is not yet set.

This allows testing the full Pandas/NumPy statistical engine, mobile PWA UI,
and market-routing UX immediately while waiting for a live CMC Pro API key.
Once CMC_PRO_API_KEY is provided in .env, all endpoints switch automatically to live CMC calls.
"""

import math
from datetime import UTC, datetime, timedelta
from typing import Any

PREVIEW_ASSETS = [
    {
        "id": 1,
        "name": "Bitcoin",
        "symbol": "BTC",
        "slug": "bitcoin",
        "cmc_rank": 1,
        "base_price": 94250.0,
        "volume_24h": 42800000000.0,
        "market_cap": 1865000000000.0,
        "pct_1h": 0.42,
        "pct_24h": 2.15,
        "pct_7d": 5.80,
        "pct_30d": 12.40,
        "regime": "momentum",
        "website": "https://bitcoin.org",
        "explorer": "https://blockchain.coinmarketcap.com/chain/bitcoin",
        "twitter": "https://twitter.com/bitcoin",
        "description": "Red monetaria descentralizada peer-to-peer y reserva digital de mayor capitalización.",
        "pairs": [
            (
                "Binance",
                "binance",
                "BTC/USDT",
                "spot",
                94248.50,
                4120000000.0,
                "https://www.binance.com/en/trade/BTC_USDT",
            ),
            (
                "Coinbase Exchange",
                "coinbase-exchange",
                "BTC/USD",
                "spot",
                94265.10,
                1480000000.0,
                "https://www.coinbase.com/advanced-trade/spot/BTC-USD",
            ),
            ("OKX", "okx", "BTC/USDT", "spot", 94242.00, 1120000000.0, "https://www.okx.com/trade-spot/btc-usdt"),
            (
                "Bybit",
                "bybit",
                "BTC/USDT",
                "spot",
                94251.40,
                980000000.0,
                "https://www.bybit.com/en/trade/spot/BTC/USDT",
            ),
            ("Kraken", "kraken", "BTC/USD", "spot", 94258.00, 410000000.0, "https://pro.kraken.com/app/trade/btc-usd"),
        ],
    },
    {
        "id": 1027,
        "name": "Ethereum",
        "symbol": "ETH",
        "slug": "ethereum",
        "cmc_rank": 2,
        "base_price": 3180.0,
        "volume_24h": 24900000000.0,
        "market_cap": 383200000000.0,
        "pct_1h": -0.65,
        "pct_24h": -6.85,
        "pct_7d": -11.40,
        "pct_30d": -9.20,
        "regime": "discount",
        "website": "https://ethereum.org",
        "explorer": "https://etherscan.io",
        "twitter": "https://twitter.com/ethereum",
        "description": "Plataforma líder de contratos inteligentes, DeFi, rollups y tokenización.",
        "pairs": [
            (
                "Binance",
                "binance",
                "ETH/USDT",
                "spot",
                3179.40,
                3150000000.0,
                "https://www.binance.com/en/trade/ETH_USDT",
            ),
            (
                "Coinbase Exchange",
                "coinbase-exchange",
                "ETH/USD",
                "spot",
                3181.80,
                1120000000.0,
                "https://www.coinbase.com/advanced-trade/spot/ETH-USD",
            ),
            (
                "Uniswap v3 (Ethereum)",
                "uniswap-v3",
                "WETH/USDC",
                "dex",
                3180.10,
                640000000.0,
                "https://app.uniswap.org/swap",
            ),
            ("OKX", "okx", "ETH/USDT", "spot", 3178.95, 890000000.0, "https://www.okx.com/trade-spot/eth-usdt"),
            ("Kraken", "kraken", "ETH/USD", "spot", 3181.20, 310000000.0, "https://pro.kraken.com/app/trade/eth-usd"),
        ],
    },
    {
        "id": 5426,
        "name": "Solana",
        "symbol": "SOL",
        "slug": "solana",
        "cmc_rank": 4,
        "base_price": 178.4,
        "volume_24h": 6850000000.0,
        "market_cap": 84900000000.0,
        "pct_1h": 1.35,
        "pct_24h": 8.92,
        "pct_7d": 16.40,
        "pct_30d": 28.10,
        "regime": "overheated",
        "website": "https://solana.com",
        "explorer": "https://solscan.io",
        "twitter": "https://twitter.com/solana",
        "description": "Blockchain de alto rendimiento enfocada en baja latencia y mercados on-chain.",
        "pairs": [
            (
                "Binance",
                "binance",
                "SOL/USDT",
                "spot",
                178.38,
                1280000000.0,
                "https://www.binance.com/en/trade/SOL_USDT",
            ),
            ("Raydium", "raydium", "SOL/USDC", "dex", 178.42, 740000000.0, "https://raydium.io/swap/"),
            (
                "Coinbase Exchange",
                "coinbase-exchange",
                "SOL/USD",
                "spot",
                178.55,
                540000000.0,
                "https://www.coinbase.com/advanced-trade/spot/SOL-USD",
            ),
            ("Bybit", "bybit", "SOL/USDT", "spot", 178.35, 490000000.0, "https://www.bybit.com/en/trade/spot/SOL/USDT"),
        ],
    },
    {
        "id": 1975,
        "name": "Chainlink",
        "symbol": "LINK",
        "slug": "chainlink",
        "cmc_rank": 11,
        "base_price": 16.25,
        "volume_24h": 740000000.0,
        "market_cap": 10350000000.0,
        "pct_1h": -0.90,
        "pct_24h": -8.10,
        "pct_7d": -13.60,
        "pct_30d": -10.80,
        "regime": "discount",
        "website": "https://chain.link",
        "explorer": "https://etherscan.io/token/0x514910771af9ca656af840dff83e8264ecf986ca",
        "twitter": "https://twitter.com/chainlink",
        "description": "Red estándar de oráculos descentralizados e interoperabilidad entre blockchains y RWA.",
        "pairs": [
            (
                "Binance",
                "binance",
                "LINK/USDT",
                "spot",
                16.24,
                195000000.0,
                "https://www.binance.com/en/trade/LINK_USDT",
            ),
            (
                "Coinbase Exchange",
                "coinbase-exchange",
                "LINK/USD",
                "spot",
                16.26,
                98000000.0,
                "https://www.coinbase.com/advanced-trade/spot/LINK-USD",
            ),
            (
                "Uniswap v3 (Ethereum)",
                "uniswap-v3",
                "LINK/WETH",
                "dex",
                16.25,
                22000000.0,
                "https://app.uniswap.org/swap",
            ),
            ("Kraken", "kraken", "LINK/USD", "spot", 16.26, 31000000.0, "https://pro.kraken.com/app/trade/link-usd"),
        ],
    },
    {
        "id": 5805,
        "name": "Avalanche",
        "symbol": "AVAX",
        "slug": "avalanche",
        "cmc_rank": 12,
        "base_price": 29.60,
        "volume_24h": 620000000.0,
        "market_cap": 12100000000.0,
        "pct_1h": -0.35,
        "pct_24h": -5.40,
        "pct_7d": -9.80,
        "pct_30d": -6.50,
        "regime": "discount",
        "website": "https://www.avax.network",
        "explorer": "https://snowtrace.io",
        "twitter": "https://twitter.com/avax",
        "description": "Plataforma de subredes y contratos inteligentes orientada a finanzas institucionales.",
        "pairs": [
            (
                "Binance",
                "binance",
                "AVAX/USDT",
                "spot",
                29.59,
                175000000.0,
                "https://www.binance.com/en/trade/AVAX_USDT",
            ),
            (
                "Coinbase Exchange",
                "coinbase-exchange",
                "AVAX/USD",
                "spot",
                29.63,
                82000000.0,
                "https://www.coinbase.com/advanced-trade/spot/AVAX-USD",
            ),
            ("OKX", "okx", "AVAX/USDT", "spot", 29.58, 64000000.0, "https://www.okx.com/trade-spot/avax-usdt"),
        ],
    },
    {
        "id": 1839,
        "name": "BNB",
        "symbol": "BNB",
        "slug": "bnb",
        "cmc_rank": 5,
        "base_price": 628.5,
        "volume_24h": 2150000000.0,
        "market_cap": 91400000000.0,
        "pct_1h": 0.15,
        "pct_24h": 1.10,
        "pct_7d": 2.40,
        "pct_30d": 4.90,
        "regime": "neutral",
        "website": "https://www.bnbchain.org",
        "explorer": "https://bscscan.com",
        "twitter": "https://twitter.com/bnbchain",
        "description": "Activo nativo del ecosistema BNB Chain y descuentos de operación.",
        "pairs": [
            (
                "Binance",
                "binance",
                "BNB/USDT",
                "spot",
                628.45,
                790000000.0,
                "https://www.binance.com/en/trade/BNB_USDT",
            ),
            (
                "PancakeSwap v3 (BSC)",
                "pancakeswap-v3",
                "WBNB/USDT",
                "dex",
                628.55,
                190000000.0,
                "https://pancakeswap.finance/swap",
            ),
            ("OKX", "okx", "BNB/USDT", "spot", 628.40, 140000000.0, "https://www.okx.com/trade-spot/bnb-usdt"),
        ],
    },
    {
        "id": 52,
        "name": "XRP",
        "symbol": "XRP",
        "slug": "xrp",
        "cmc_rank": 3,
        "base_price": 2.18,
        "volume_24h": 5400000000.0,
        "market_cap": 124500000000.0,
        "pct_1h": 0.85,
        "pct_24h": 4.65,
        "pct_7d": 11.20,
        "pct_30d": 19.30,
        "regime": "overheated",
        "website": "https://xrpl.org",
        "explorer": "https://livenet.xrpl.org",
        "twitter": "https://twitter.com/Ripple",
        "description": "Red de liquidación de pagos transfronterizos de bajo costo y rápida confirmación.",
        "pairs": [
            ("Binance", "binance", "XRP/USDT", "spot", 2.179, 920000000.0, "https://www.binance.com/en/trade/XRP_USDT"),
            (
                "Upbit",
                "upbit",
                "XRP/KRW",
                "spot",
                2.184,
                710000000.0,
                "https://upbit.com/exchange?code=CRIX.UPBIT.KRW-XRP",
            ),
            (
                "Coinbase Exchange",
                "coinbase-exchange",
                "XRP/USD",
                "spot",
                2.181,
                490000000.0,
                "https://www.coinbase.com/advanced-trade/spot/XRP-USD",
            ),
        ],
    },
    {
        "id": 20947,
        "name": "Sui",
        "symbol": "SUI",
        "slug": "sui",
        "cmc_rank": 14,
        "base_price": 2.74,
        "volume_24h": 1180000000.0,
        "market_cap": 8150000000.0,
        "pct_1h": 1.90,
        "pct_24h": 11.40,
        "pct_7d": 18.90,
        "pct_30d": 32.50,
        "regime": "overheated",
        "website": "https://sui.io",
        "explorer": "https://suiscan.xyz",
        "twitter": "https://twitter.com/SuiNetwork",
        "description": "Blockchain Layer 1 basada en Move con ejecución paralela orientada a apps de consumo.",
        "pairs": [
            ("Binance", "binance", "SUI/USDT", "spot", 2.739, 340000000.0, "https://www.binance.com/en/trade/SUI_USDT"),
            ("OKX", "okx", "SUI/USDT", "spot", 2.741, 180000000.0, "https://www.okx.com/trade-spot/sui-usdt"),
            ("Cetus", "cetus", "SUI/USDC", "dex", 2.740, 88000000.0, "https://app.cetus.zone/"),
        ],
    },
    {
        "id": 2010,
        "name": "Cardano",
        "symbol": "ADA",
        "slug": "cardano",
        "cmc_rank": 9,
        "base_price": 0.74,
        "volume_24h": 890000000.0,
        "market_cap": 26100000000.0,
        "pct_1h": -0.20,
        "pct_24h": -3.15,
        "pct_7d": -4.10,
        "pct_30d": 1.20,
        "regime": "neutral",
        "website": "https://cardano.org",
        "explorer": "https://cardanoscan.io",
        "twitter": "https://twitter.com/Cardano",
        "description": "Plataforma Proof-of-Stake desarrollada mediante investigación revisada por pares.",
        "pairs": [
            (
                "Binance",
                "binance",
                "ADA/USDT",
                "spot",
                0.7398,
                225000000.0,
                "https://www.binance.com/en/trade/ADA_USDT",
            ),
            (
                "Coinbase Exchange",
                "coinbase-exchange",
                "ADA/USD",
                "spot",
                0.7405,
                92000000.0,
                "https://www.coinbase.com/advanced-trade/spot/ADA-USD",
            ),
            ("Kraken", "kraken", "ADA/USD", "spot", 0.7402, 48000000.0, "https://pro.kraken.com/app/trade/ada-usd"),
        ],
    },
    {
        "id": 28782,
        "name": "Ondo",
        "symbol": "ONDO",
        "slug": "ondo-finance",
        "cmc_rank": 28,
        "base_price": 1.18,
        "volume_24h": 310000000.0,
        "market_cap": 3720000000.0,
        "pct_1h": -0.45,
        "pct_24h": -6.20,
        "pct_7d": -10.50,
        "pct_30d": -7.40,
        "regime": "discount",
        "website": "https://ondo.finance",
        "explorer": "https://etherscan.io/token/0xfaba6f8e4a5e8ab82f62fe7c39859fa577269be3",
        "twitter": "https://twitter.com/OndoFinance",
        "description": "Protocolo referente de activos del mundo real (RWA) y bonos del tesoro tokenizados.",
        "pairs": [
            (
                "Coinbase Exchange",
                "coinbase-exchange",
                "ONDO/USD",
                "spot",
                1.181,
                88000000.0,
                "https://www.coinbase.com/advanced-trade/spot/ONDO-USD",
            ),
            ("Bybit", "bybit", "ONDO/USDT", "spot", 1.179, 76000000.0, "https://www.bybit.com/en/trade/spot/ONDO/USDT"),
            (
                "Uniswap v3 (Ethereum)",
                "uniswap-v3",
                "ONDO/USDC",
                "dex",
                1.180,
                19000000.0,
                "https://app.uniswap.org/swap",
            ),
        ],
    },
]


def _asset_map_by_id() -> dict[int, dict[str, Any]]:
    return {a["id"]: a for a in PREVIEW_ASSETS}


def get_preview_listings() -> list[dict[str, Any]]:
    now_iso = datetime.now(UTC).isoformat()
    items = []
    for asset in PREVIEW_ASSETS:
        items.append(
            {
                "id": asset["id"],
                "name": asset["name"],
                "symbol": asset["symbol"],
                "slug": asset["slug"],
                "cmc_rank": asset["cmc_rank"],
                "num_market_pairs": 120 + asset["cmc_rank"] * 15,
                "quote": {
                    "USD": {
                        "price": asset["base_price"],
                        "volume_24h": asset["volume_24h"],
                        "percent_change_1h": asset["pct_1h"],
                        "percent_change_24h": asset["pct_24h"],
                        "percent_change_7d": asset["pct_7d"],
                        "percent_change_30d": asset["pct_30d"],
                        "market_cap": asset["market_cap"],
                        "last_updated": now_iso,
                    }
                },
            }
        )
    return items


def get_preview_historical(asset_id: int, days: int = 180) -> list[dict[str, Any]]:
    """Generate deterministic multi-cycle historical series so empirical rebound backtesting works realistically."""
    asset = _asset_map_by_id().get(asset_id, PREVIEW_ASSETS[0])
    target_price = asset["base_price"]
    base_vol = asset["volume_24h"]
    regime = asset["regime"]
    seed = asset["id"] % 97

    # Construct multi-regime historical path with realistic pullbacks & recoveries
    raw_points = []
    now = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    for i in range(days):
        t = i / max(days - 1, 1)
        wave_a = 0.09 * math.sin(2 * math.pi * (i + seed) / 41.0)
        wave_b = 0.05 * math.cos(2 * math.pi * (i + seed * 2) / 23.0)
        wave_c = 0.03 * math.sin(2 * math.pi * (i * 1.9 + seed) / 11.0)
        regime_shift = -0.07 * math.sin(math.pi * t * 1.6)
        factor = 1.0 + wave_a + wave_b + wave_c + regime_shift
        raw_points.append(max(factor, 0.55))

    # Shape tail to match the asset's regime (dip, neutral, or overheated)
    n = len(raw_points)
    if regime == "discount":
        for idx in range(max(0, n - 12), n):
            progress = (idx - (n - 12)) / 11.0
            raw_points[idx] *= 1.0 - 0.11 * progress
    elif regime == "overheated":
        for idx in range(max(0, n - 12), n):
            progress = (idx - (n - 12)) / 11.0
            raw_points[idx] *= 1.0 + 0.12 * progress

    scale = target_price / raw_points[-1]
    quotes = []
    for i, raw in enumerate(raw_points):
        ts = (now - timedelta(days=days - 1 - i)).isoformat()
        price = round(raw * scale, 6 if target_price < 5 else 2)
        vol_wave = 1.0 + 0.35 * abs(math.sin((i + seed) * 0.4))
        if i >= n - 2 and regime != "neutral":
            vol_wave *= 1.45
        quotes.append(
            {
                "timestamp": ts,
                "quote": {
                    "USD": {
                        "price": price,
                        "volume": round(base_vol * 0.72 * vol_wave, 2),
                        "market_cap": round(price * (asset["market_cap"] / target_price), 2),
                        "timestamp": ts,
                    }
                },
            }
        )
    return quotes


def get_preview_market_pairs(asset_id: int) -> dict[str, Any]:
    asset = _asset_map_by_id().get(asset_id, PREVIEW_ASSETS[0])
    now_iso = datetime.now(UTC).isoformat()
    total_vol = sum(p[5] for p in asset["pairs"]) or 1.0
    pairs = []
    for ex_name, ex_slug, pair_str, cat, price, vol, url in asset["pairs"]:
        pairs.append(
            {
                "exchange": {"id": hash(ex_slug) % 1000 + 100, "name": ex_name, "slug": ex_slug},
                "market_pair": pair_str,
                "category": cat,
                "fee_type": "percentage",
                "market_url": url,
                "volume_24h": vol,
                "volume_percentage": round((vol / total_vol) * 100, 2),
                "price": price,
                "quote": {"USD": {"price": price, "volume_24h": vol, "last_updated": now_iso}},
                "last_updated": now_iso,
            }
        )
    return {
        "id": asset["id"],
        "name": asset["name"],
        "symbol": asset["symbol"],
        "slug": asset["slug"],
        "num_market_pairs": 120 + asset["cmc_rank"] * 15,
        "market_pairs": pairs,
    }


def get_preview_info(asset_id: int) -> dict[str, Any]:
    asset = _asset_map_by_id().get(asset_id, PREVIEW_ASSETS[0])
    return {
        "id": asset["id"],
        "name": asset["name"],
        "symbol": asset["symbol"],
        "slug": asset["slug"],
        "description": asset["description"],
        "logo": f"https://s2.coinmarketcap.com/static/img/coins/64x64/{asset['id']}.png",
        "urls": {
            "website": [asset["website"]],
            "explorer": [asset["explorer"]],
            "twitter": [asset["twitter"]],
        },
    }


def get_preview_fear_greed() -> dict[str, Any]:
    return {
        "timestamp": str(int(datetime.now(UTC).timestamp())),
        "value": 34,
        "value_classification": "Fear",
    }
