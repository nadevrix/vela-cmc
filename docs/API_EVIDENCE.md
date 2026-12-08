# Evidence of real CoinMarketCap API calls

Real responses captured by Vela with the hackathon's Startup-plan key on 2026-12-08, trimmed for readability. Each block shows the exact request and what CMC returned, including `status.credit_count`. The last one shows the `1006` plan error that made us rebuild "where to buy" on the DEX API.

The key is **not** in this repository: the app reads it from `.env` locally and from an environment variable in production.

The app's **Data** tab shows the same information live: endpoint, parameters, credits spent and the JSON received.

## `GET /v1/cryptocurrency/listings/latest`

```bash
curl -s "https://pro-api.coinmarketcap.com/v1/cryptocurrency/listings/latest?start=1&limit=2&convert=USD" \
  -H "X-CMC_PRO_API_KEY: $CMC_PRO_API_KEY"
```

```json
{
  "status": {
    "timestamp": "2026-12-08T14:59:53.020Z",
    "error_code": 0,
    "error_message": null,
    "elapsed": 93,
    "credit_count": 1,
    "total_count": 7752,
    "notice": null
  },
  "data": [
    {
      "id": 1,
      "name": "Bitcoin",
      "symbol": "BTC",
      "cmc_rank": 1,
      "tags": [
        "mineable",
        "pow",
        "sha-256"
      ],
      "quote": {
        "USD": {
          "price": 46696.520136370375,
          "volume_24h": 32961978567.731586,
          "cex_volume_24h": 32892086897.89108,
          "dex_volume_24h": 69891669.84050128,
          "volume_change_24h": -24.786525400341,
          "percent_change_1h": -1.939543416635,
          "percent_change_24h": 0.395131366681,
          "percent_change_7d": -23.542545521652,
          "percent_change_30d": -38.510262980604,
          "percent_change_60d": -43.747746648368,
          "percent_change_90d": -40.834338952922,
          "market_cap": 939530482904.7617,
          "market_cap_dominance": 54.9906,
          "fully_diluted_market_cap": 980626922863.78,
          "tvl": null,
          "last_updated": "2026-12-08T14:59:52.044Z"
        }
      }
    },
    {
      "id": 1027,
      "name": "Ethereum",
      "symbol": "ETH",
      "cmc_rank": 2,
      "tags": [
        "pos",
        "smart-contracts",
        "ethereum-ecosystem"
      ],
      "quote": {
        "USD": {
          "price": 1417.5201642464224,
          "volume_24h": 11162874948.763334,
          "cex_volume_24h": 10928340614.532974,
          "dex_volume_24h": 234534334.23036253,
          "volume_change_24h": -23.682533731456,
          "percent_change_1h": -2.025351499003,
          "percent_change_24h": -2.372873211146,
          "percent_change_7d": -17.051952098414,
          "percent_change_30d": -36.667633952453,
          "percent_change_60d": -43.095097186021,
          "percent_change_90d": -43.24676369405,
          "market_cap": 173341654910.51523,
          "market_cap_dominance": 10.1632,
          "fully_diluted_market_cap": 173341654910.52,
          "tvl": null,
          "last_updated": "2026-12-08T14:59:52.082Z"
        }
      }
    }
  ]
}
```

## `GET /v3/cryptocurrency/quotes/historical`

```bash
curl -s "https://pro-api.coinmarketcap.com/v3/cryptocurrency/quotes/historical?id=1&count=3&interval=daily&convert=USD" \
  -H "X-CMC_PRO_API_KEY: $CMC_PRO_API_KEY"
```

```json
{
  "status": {
    "timestamp": "2026-12-08T14:59:53.477Z",
    "error_code": 0,
    "error_message": null,
    "elapsed": 7,
    "credit_count": 1,
    "notice": null
  },
  "data": {
    "1": {
      "id": 1,
      "symbol": "BTC",
      "quotes": [
        {
          "timestamp": "2026-12-05T00:00:00.000Z",
          "quote": {
            "USD": {
              "price": 45419.40991613455,
              "percent_change_1h": -1.19856113692,
              "percent_change_24h": -13.915326072943,
              "percent_change_7d": -24.131627424142,
              "percent_change_30d": -43.52807850073,
              "volume_24h": 95485127560.13,
              "market_cap": 913835121056.8834,
              "circulating_supply": 20119925,
              "total_supply": 20119925,
              "timestamp": "2026-12-05T00:00:00.000Z"
            }
          }
        },
        {
          "timestamp": "2026-12-06T00:00:00.000Z",
          "quote": {
            "USD": {
              "price": 43019.67023010993,
              "percent_change_1h": 0.382208041658,
              "percent_change_24h": -5.283511367619,
              "percent_change_7d": -27.481641136723,
              "percent_change_30d": -43.382364514016,
              "volume_24h": 84628325064.89,
              "market_cap": 865552538554.5446,
              "circulating_supply": 20119925,
              "total_supply": 20119925,
              "timestamp": "2026-12-06T00:00:00.000Z"
            }
          }
        }
      ]
    }
  }
}
```

## `GET /v4/dex/spot-pairs/latest`

```bash
curl -s "https://pro-api.coinmarketcap.com/v4/dex/spot-pairs/latest?network_slug=ethereum&dex_slug=uniswap-v3&base_asset_contract_address=0x6982508145454ce325ddbe47a25d4ec3d2311933" \
  -H "X-CMC_PRO_API_KEY: $CMC_PRO_API_KEY"
```

```json
{
  "status": {
    "timestamp": "2026-12-08T14:59:54.584Z",
    "error_code": "0",
    "error_message": "",
    "elapsed": 710,
    "credit_count": 1
  },
  "data": [
    {
      "quote": [
        {
          "convert_id": "2781",
          "price": 3.6966342069563515e-06,
          "price_by_quote_asset": 2.585899907e-09,
          "last_updated": "2026-12-08T14:55:47.000Z",
          "volume_24h": 83220.67640142758,
          "percent_change_price_1h": -0.0049,
          "percent_change_price_24h": 0.0167,
          "liquidity": 2214644.777255182,
          "fully_diluted_value": 1555136673.5450869
        }
      ],
      "scroll_id": "MTAw",
      "contract_address": "0x11950d141ecb863f01007add7d1a342041227b58",
      "name": "PEPE/WETH",
      "base_asset_id": null,
      "base_asset_ucid": "24478",
      "base_asset_name": "Pepe",
      "base_asset_symbol": "PEPE",
      "base_asset_contract_address": "0x6982508145454ce325ddbe47a25d4ec3d2311933",
      "quote_asset_id": null,
      "quote_asset_ucid": "2396",
      "quote_asset_name": "Wrapped Ether",
      "quote_asset_symbol": "WETH",
      "quote_asset_contract_address": "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2",
      "dex_id": "1348",
      "dex_slug": "uniswap-v3",
      "network_id": "1",
      "network_slug": "Ethereum",
      "last_updated": "2026-12-08T14:55:47.000Z",
      "created_at": null
    }
  ]
}
```

## `GET /v3/fear-and-greed/latest`

```bash
curl -s "https://pro-api.coinmarketcap.com/v3/fear-and-greed/latest" \
  -H "X-CMC_PRO_API_KEY: $CMC_PRO_API_KEY"
```

```json
{
  "status": {
    "timestamp": "2026-12-08T14:59:54.913Z",
    "error_code": "0",
    "error_message": "",
    "elapsed": 5,
    "credit_count": 1
  },
  "data": {
    "value": 3,
    "update_time": "2026-12-08T14:53:10.017Z",
    "value_classification": "Extreme fear"
  }
}
```

## `GET /v2/cryptocurrency/market-pairs/latest`

```bash
curl -s "https://pro-api.coinmarketcap.com/v2/cryptocurrency/market-pairs/latest?id=1027&limit=3&aux=market_url" \
  -H "X-CMC_PRO_API_KEY: $CMC_PRO_API_KEY"
```

```json
{
  "status": {
    "timestamp": "2026-12-08T14:59:55.147Z",
    "error_code": 1006,
    "error_message": "Your API Key subscription plan doesn't support this endpoint.",
    "elapsed": 0,
    "credit_count": 0,
    "notice": null
  },
  "data": null
}
```
