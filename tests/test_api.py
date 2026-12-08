"""End-to-end API & statistical engine tests for Vela."""

import os

# Tests run offline in preview mode: never spend real CMC credits (env vars override .env).
os.environ["CMC_PRO_API_KEY"] = ""
os.environ["ALERT_INTERVAL_MINUTES"] = "0"
os.environ["NTFY_TOPIC"] = ""
os.environ["TELEGRAM_BOT_TOKEN"] = ""

import asyncio
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from app import notifier
from app.cmc_client import CMCClient, _extract_quotes, _rescale_quotes
from app.main import app
from app.preview_data import get_preview_historical
from app.stats_engine import analyze_asset, simulate_signal_strategy


class VelaAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # Keep test alerts out of the real data/ folder shown in the demo.
        cls._tmp = tempfile.TemporaryDirectory()
        cls._patches = [
            mock.patch.object(notifier, "ALERTS_FILE", Path(cls._tmp.name) / "alerts.json"),
            mock.patch.object(notifier, "RULES_FILE", Path(cls._tmp.name) / "alert_rules.json"),
        ]
        for p in cls._patches:
            p.start()
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls) -> None:
        for p in cls._patches:
            p.stop()
        cls._tmp.cleanup()

    def test_static_pwa_shell(self) -> None:
        for path in (
            "/",
            "/manifest.json",
            "/sw.js",
            "/static/styles.css",
            "/static/app.js",
            "/static/assets/logo.svg",
            "/static/assets/icon-192.png",
        ):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, msg=f"Failed path: {path}")

    def test_health(self) -> None:
        resp = self.client.get("/api/health")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "ok")
        self.assertIn("pandas", body["python_libs"])
        self.assertIn("numpy", body["python_libs"])

    def test_radar_and_stats_layers(self) -> None:
        resp = self.client.get("/api/radar?limit=6")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        assets = body["assets"]
        self.assertGreaterEqual(len(assets), 5)

        first = assets[0]
        self.assertIn("simple", first)
        self.assertIn("technical", first)
        self.assertGreater(len(first["chart_series"]), 10)

        # Verify plain-Spanish user layer fields
        simple = first["simple"]
        self.assertTrue(simple["badge"])
        self.assertTrue(simple["action_hint"])
        self.assertTrue(0 <= simple["probability_pct"] <= 100)

        # Verify quantitative layer fields
        tech = first["technical"]
        self.assertIn("z_score_30d", tech)
        self.assertIn("rsi_14", tech)
        self.assertGreaterEqual(tech["sample_events"], 1)

    def test_asset_detail_and_market_router(self) -> None:
        resp = self.client.get("/api/asset/ETH")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["asset"]["symbol"], "ETH")
        markets = body["markets"]
        self.assertGreaterEqual(len(markets), 3)
        self.assertTrue(markets[0]["market_url"].startswith("https://"))
        self.assertTrue(body["simulation"]["available"])

    def test_search(self) -> None:
        resp = self.client.get("/api/search?q=ondo")
        self.assertEqual(resp.status_code, 200)
        results = resp.json()["results"]
        self.assertTrue(any(r["symbol"] == "ONDO" for r in results))

    def test_alerts_and_inspector(self) -> None:
        eval_resp = self.client.post("/api/alerts/evaluate", json={"force_best_if_none": True})
        self.assertEqual(eval_resp.status_code, 200)
        eval_body = eval_resp.json()
        self.assertGreaterEqual(eval_body["triggered_count"], 1)

        insp_resp = self.client.get("/api/inspector")
        self.assertEqual(insp_resp.status_code, 200)
        self.assertGreaterEqual(len(insp_resp.json()["calls"]), 1)

    def test_history_source_is_reported(self) -> None:
        body = self.client.get("/api/asset/BTC").json()
        self.assertIn(body["asset"]["history"]["source"], ("cmc", "simulated", "simulated_generic"))
        self.assertGreater(body["asset"]["history"]["points"], 10)


class FallbackAndParsingTests(unittest.TestCase):
    def test_rescaled_fallback_gives_sane_stats_for_unknown_asset(self) -> None:
        # An unknown coin worth $0.00002 must not inherit BTC's $94k history (absurd z-scores).
        quotes = _rescale_quotes(get_preview_historical(999999, days=180), 0.00002)
        last = quotes[-1]["quote"]["USD"]["price"]
        self.assertAlmostEqual(last, 0.00002, places=9)
        item = {"id": 999999, "name": "Tiny", "symbol": "TNY", "quote": {"USD": {"price": 0.00002}}}
        tech = analyze_asset(item, quotes)["technical"]
        self.assertLess(abs(tech["z_score_30d"]), 10)

    def test_unknown_asset_gets_no_foreign_markets(self) -> None:
        with mock.patch("app.cmc_client.get_settings") as gs:
            gs.return_value.is_live_cmc = False
            res = asyncio.run(CMCClient().get_market_pairs(999999))
        self.assertEqual(res["data"]["market_pairs"], [])

    def test_extract_quotes_shapes(self) -> None:
        q = [{"timestamp": "t", "quote": {"USD": {"price": 1}}}]
        self.assertEqual(_extract_quotes({"1": {"id": 1, "quotes": q}}, 1), q)
        self.assertEqual(_extract_quotes({"id": 1, "quotes": q}, 1), q)
        self.assertEqual(_extract_quotes([{"id": 1, "quotes": q}], 1), q)
        self.assertEqual(_extract_quotes({"1": [{"id": 1, "quotes": q}]}, 1), q)

    def test_simulator_buys_low_sells_high(self) -> None:
        # Flat at 100, dip to 80, recover above its average (110): the rule should buy the dip and sell the recovery.
        prices = [100.0] * 40 + [80.0] * 3 + [110.0] * 10
        quotes = [
            {"timestamp": f"2026-01-{(i % 28) + 1:02d}", "quote": {"USD": {"price": p}}} for i, p in enumerate(prices)
        ]
        sim = simulate_signal_strategy(quotes)
        self.assertTrue(sim["available"])
        self.assertEqual([t["type"] for t in sim["trades"]], ["buy", "sell"])
        self.assertGreater(sim["strategy_final"], sim["hold_final"])
        self.assertFalse(simulate_signal_strategy(quotes[:20])["available"])

    def test_alert_cooldown(self) -> None:
        recent = [{"asset_id": 1027, "reason": "discount", "timestamp": datetime.now(UTC).isoformat()}]
        with mock.patch.object(notifier, "_load_json", return_value=recent):
            self.assertTrue(notifier._in_cooldown(1027, "discount", 6))
            self.assertFalse(notifier._in_cooldown(1027, "surge", 6))
            self.assertFalse(notifier._in_cooldown(1027, "discount", 0))


if __name__ == "__main__":
    unittest.main()
