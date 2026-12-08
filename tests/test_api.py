"""End-to-end API & statistical engine tests for Vela."""

import os

# Tests run offline in preview mode: never spend real CMC credits (env vars override .env).
os.environ["CMC_PRO_API_KEY"] = ""
os.environ["ALERT_INTERVAL_MINUTES"] = "0"
os.environ["NTFY_TOPIC"] = ""
os.environ["TELEGRAM_BOT_TOKEN"] = ""

import asyncio
import re
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from app import ai_model, notifier, snapshot
from app.cmc_client import CMCClient, _extend_to_today, _extract_quotes, _rescale_quotes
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


class SnapshotFallbackTests(unittest.TestCase):
    """When the plan refuses a call, real snapshot data is used instead of demo data."""

    def setUp(self) -> None:
        if not snapshot.available():
            self.skipTest("no snapshot file")
        self.client = CMCClient()
        plan_error = RuntimeError("CMC x: Your API Key subscription plan doesn't support this endpoint.")
        self.patches = [
            mock.patch("app.cmc_client.get_settings", return_value=mock.Mock(is_live_cmc=True)),
            mock.patch.object(self.client, "_request_live", side_effect=plan_error),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self) -> None:
        for p in self.patches:
            p.stop()

    def test_history_comes_from_snapshot(self) -> None:
        res = asyncio.run(self.client.get_historical_quotes(1, days=180, live_price=12345.0))
        self.assertEqual(res["source"], "cmc_snapshot")
        self.assertEqual(res["snapshot_at"], snapshot.taken_at())
        self.assertGreaterEqual(len(res["quotes"]), 180)

    def test_old_snapshot_is_extended_with_todays_price(self) -> None:
        old = [{"timestamp": "2026-01-01T00:00:00Z", "quote": {"USD": {"price": 1.0}}}]
        extended = _extend_to_today(old, live_price=2.0)
        self.assertEqual(len(extended), 2)
        self.assertEqual(extended[-1]["quote"]["USD"]["price"], 2.0)
        self.assertEqual(_extend_to_today(old, live_price=None), old)

    def test_listings_info_and_dex_come_from_snapshot(self) -> None:
        listings = asyncio.run(self.client.get_listings(limit=10))
        self.assertEqual(listings["mode"], "snapshot")
        self.assertTrue(any(x["symbol"] == "BTC" for x in listings["data"]))
        info = asyncio.run(self.client.get_asset_info(1))
        self.assertEqual(info["mode"], "snapshot")
        dex = asyncio.run(self.client.get_dex_markets(1, info["data"]))
        self.assertTrue(dex["pairs"])
        self.assertEqual(dex["snapshot_at"], snapshot.taken_at())

    def test_snapshot_holds_no_secrets(self) -> None:
        raw = snapshot.SNAPSHOT_PATH.read_text(encoding="utf-8")
        self.assertNotIn("X-CMC_PRO_API_KEY", raw)
        self.assertIsNone(re.search(r"\b[0-9a-f]{32}\b", raw), "looks like an API key")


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


class AIModelTests(unittest.TestCase):
    def test_features_never_look_ahead(self) -> None:
        idx = pd.date_range("2026-01-01", periods=140, freq="D")
        rng = np.random.default_rng(7)
        prices = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.03, len(idx)))), index=idx)
        volumes = pd.Series(rng.uniform(1e6, 2e6, len(idx)), index=idx)
        before = ai_model.build_features(prices, volumes, prices)
        changed = prices.copy()
        changed.iloc[120:] *= 3  # rewrite the "future"
        after = ai_model.build_features(changed, volumes, changed)
        pd.testing.assert_frame_equal(before.iloc[:120], after.iloc[:120])

    def test_logistic_regression_learns_a_clear_signal(self) -> None:
        rng = np.random.default_rng(1)
        x = rng.normal(size=(600, 3))
        y = (x[:, 0] - 0.5 * x[:, 1] > 0).astype(float)
        model = ai_model.fit_logistic(x, y)
        self.assertGreater(((model.proba(x) >= 0.5) == (y == 1)).mean(), 0.9)

    def test_model_card_is_out_of_sample_and_honest(self) -> None:
        card = ai_model.model_card()
        if card is None:
            self.skipTest("no training data")
        ev = card["evaluation"]
        self.assertLess(ev["data_from"], ev["test_from"])
        self.assertTrue(0 <= ev["accuracy"] <= 1 and 0 <= ev["auc"] <= 1)
        ap = card["autopilot"]
        self.assertEqual(len(ap["equity"]), len(ap["dates"]))
        self.assertEqual(ap["start"], ap["dates"][0])

    def test_prediction_has_probability_action_and_reasons(self) -> None:
        if ai_model.trained() is None:
            self.skipTest("no training data")
        quotes = snapshot.history(1027) or get_preview_historical(1027, days=180)
        btc = snapshot.history(1) or get_preview_historical(1, days=180)
        pred = ai_model.predict(quotes, btc)
        self.assertIsNotNone(pred)
        self.assertTrue(0 <= pred["probability"] <= 1)
        self.assertIn(pred["action"], ("buy", "wait", "avoid"))
        self.assertEqual(len(pred["reasons"]), 3)

    def test_ai_endpoint(self) -> None:
        if ai_model.trained() is None:
            self.skipTest("no training data")
        body = TestClient(app).get("/api/ai").json()
        self.assertIn(body["confidence"], ("high", "medium", "low"))
        self.assertTrue(body["today"])
