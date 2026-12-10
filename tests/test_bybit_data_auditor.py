import unittest
from decimal import Decimal

from tools.bybit_data_auditor import (
    AuditError,
    SYMBOLS,
    decimal_value,
    summarize_candles,
    validate_candle,
    run_audit,
)


class DecimalValidationTests(unittest.TestCase):
    def test_accepts_exact_decimal_string(self):
        self.assertEqual(decimal_value("0.00000001", "price"), Decimal("0.00000001"))

    def test_rejects_float(self):
        with self.assertRaises(AuditError):
            decimal_value(0.1, "price")

    def test_rejects_non_finite(self):
        with self.assertRaises(AuditError):
            decimal_value("NaN", "price")


class CandleValidationTests(unittest.TestCase):
    def test_valid_last_price_candle(self):
        row = ["60000", "100", "110", "90", "105", "12.5", "1300"]
        self.assertEqual(validate_candle(row, "last_price_1m"), 60000)

    def test_rejects_invalid_ohlc(self):
        row = ["60000", "100", "99", "90", "105", "1", "100"]
        with self.assertRaises(AuditError):
            validate_candle(row, "last_price_1m")

    def test_detects_duplicate_and_gap(self):
        rows = [
            ["60000", "100", "110", "90", "105", "1", "100"],
            ["60000", "100", "110", "90", "105", "1", "100"],
            ["180000", "100", "110", "90", "105", "1", "100"],
        ]
        result = summarize_candles(rows, "last_price_1m", 60000, 180000)
        self.assertEqual(result["duplicate_count"], 1)
        self.assertEqual(result["gap_count"], 1)
        self.assertFalse(result["complete_for_requested_window"])

    def test_incomplete_window_edges_are_not_marked_complete(self):
        rows = [
            ["120000", "100", "110", "90", "105", "1", "100"],
            ["180000", "100", "110", "90", "105", "1", "100"],
        ]
        result = summarize_candles(rows, "last_price_1m", 60000, 180000)
        self.assertFalse(result["complete_for_requested_window"])

    def test_complete_window_requires_every_minute(self):
        rows = [
            ["60000", "100", "110", "90", "105", "1", "100"],
            ["120000", "100", "110", "90", "105", "1", "100"],
            ["180000", "100", "110", "90", "105", "1", "100"],
        ]
        result = summarize_candles(rows, "last_price_1m", 60000, 180000)
        self.assertTrue(result["complete_for_requested_window"])
        self.assertEqual(result["expected_candle_count"], 3)


class ConnectivityTests(unittest.TestCase):
    def test_server_time_failure_stops_symbol_requests(self):
        class BlockedClient:
            raw_hashes = []
            raw_dir = None
            calls = []

            def get(self, path, params):
                self.calls.append(path)
                raise AuditError("HTTP 403 blocked")

        client = BlockedClient()
        report = run_audit(["BTCUSDT"], 1, client=client)
        self.assertEqual(client.calls, ["/v5/market/time"])
        self.assertEqual(report["connectivity_status"], "BLOCKED_OR_UNAVAILABLE")
        self.assertFalse(report["symbols"][0]["p0_data_ready"])


class UniverseTests(unittest.TestCase):
    def test_fixed_five_symbol_universe(self):
        self.assertEqual(SYMBOLS, ("BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "BNBUSDT"))


if __name__ == "__main__":
    unittest.main()
