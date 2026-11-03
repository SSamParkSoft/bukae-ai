from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import socket
import signal
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import requests

from src.utils.settings import settings


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "measure_reference_load.py"
spec = importlib.util.spec_from_file_location("measure_reference_load", SCRIPT)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class MeasureReferenceLoadTest(unittest.TestCase):
    def test_real_analyze_path_returns_valid_result_and_metrics(self):
        output = io.StringIO()
        before = (settings.social_external_uri_instagram_enabled, settings.apify_token, settings.gemini_api_key, settings.benchmark_analysis_model_name)
        with patch.object(probe, "initialize_gemini_client", wraps=probe.initialize_gemini_client) as initialize, \
             patch.object(probe, "shutdown_gemini_client", wraps=probe.shutdown_gemini_client) as close, \
             contextlib.redirect_stdout(output):
            code = probe.main(["--concurrency", "1", "2", "--sample-interval", "0.01"])
        initialize.assert_called_once()
        close.assert_awaited_once()
        self.assertEqual(code, 0)
        self.assertEqual((settings.social_external_uri_instagram_enabled, settings.apify_token, settings.gemini_api_key, settings.benchmark_analysis_model_name), before)
        records = [json.loads(line) for line in output.getvalue().splitlines() if line.startswith("{")]
        self.assertEqual(records[0]["synthetic_apify_delay_seconds"], 0)
        self.assertEqual(records[0]["synthetic_gemini_delay_seconds"], 0)
        self.assertEqual([(r["completed"], r["failed"]) for r in records[1:]], [(1, 0), (2, 0)])
        self.assertGreater(records[1]["execution_ms"]["p50"], 0)
        self.assertIn("process_rss_sampled_max_bytes", records[1])
        self.assertIn("cgroup_current_sampled_max_bytes", records[1])

    def test_client_closes_and_signals_restore_when_stage_raises(self):
        output = io.StringIO()
        handlers = {kind: signal.getsignal(kind) for kind in (signal.SIGINT, signal.SIGTERM)}
        with patch.object(probe, "initialize_gemini_client", wraps=probe.initialize_gemini_client) as initialize, \
             patch.object(probe, "shutdown_gemini_client", wraps=probe.shutdown_gemini_client) as close, \
             patch.object(probe, "_stage", new=AsyncMock(side_effect=RuntimeError("stage failed"))), \
             contextlib.redirect_stdout(output):
            code = probe.main(["--concurrency", "1"])
        self.assertEqual(code, 1)
        initialize.assert_called_once()
        close.assert_awaited_once()
        self.assertEqual({kind: signal.getsignal(kind) for kind in handlers}, handlers)
        from src.platform.benchmark.gemini_client import get_gemini_client
        with self.assertRaisesRegex(RuntimeError, "not initialized"):
            get_gemini_client()

    def test_unexpected_network_attempt_fails_stage(self):
        def connect():
            with socket.socket() as connection:
                connection.connect(("127.0.0.1", 1))

        def sendto():
            with socket.socket(type=socket.SOCK_DGRAM) as connection:
                connection.sendto(b"x", ("127.0.0.1", 1))

        operations = (
            (requests, "get", lambda: requests.get(probe.VIDEO_URL)),
            (requests, "get", lambda: requests.get(probe.VIDEO_URL + "?other", headers={"Range": "bytes=0-255", "Accept-Encoding": "identity"}, stream=True, allow_redirects=False)),
            (requests, "get", lambda: requests.get(probe.VIDEO_URL, headers={"Range": "bytes=0-999", "Accept-Encoding": "identity"}, stream=True, allow_redirects=False)),
            (requests, "get", lambda: requests.get(probe.VIDEO_URL, headers={"Range": "bytes=0-255", "Accept-Encoding": "identity"}, stream=False, allow_redirects=False)),
            (requests, "get", lambda: requests.get(probe.VIDEO_URL, headers={"Range": "bytes=0-255", "Accept-Encoding": "identity"}, stream=True, allow_redirects=True)),
            (socket.socket, "connect", connect),
            (socket.socket, "sendto", sendto),
            (socket, "getaddrinfo", lambda: socket.getaddrinfo("example.invalid", 443)),
            (socket, "gethostbyname", lambda: socket.gethostbyname("example.invalid")),
            (socket, "gethostbyname_ex", lambda: socket.gethostbyname_ex("example.invalid")),
            (socket, "gethostbyaddr", lambda: socket.gethostbyaddr("127.0.0.1")),
        )
        for owner, name, operation in operations:
            with self.subTest(name=name):
                async def unexpected_network(_self, _context):
                    operation()

                output = io.StringIO()
                with patch.object(owner, name, side_effect=AssertionError("escaped network guard")), patch.object(probe.GeminiDirectBenchmarkAnalysisEngine, "analyze", unexpected_network), contextlib.redirect_stdout(output):
                    code = probe.main(["--concurrency", "1", "2"])
                self.assertEqual(code, 1)
                records = [json.loads(line) for line in output.getvalue().splitlines()]
                self.assertEqual(len([r for r in records if r["kind"] == "stage"]), 1)
                self.assertEqual(records[-1]["failed"], 1)
                self.assertIn("RuntimeError", records[-1]["error_types"])

    def test_invalid_provider_response_fails_without_fabricated_success(self):
        output = io.StringIO()
        before = (settings.apify_token, settings.gemini_api_key, settings.benchmark_analysis_model_name)
        with patch.object(probe, "RESPONSE_TEXT", json.dumps({"bad": True})), contextlib.redirect_stdout(output):
            code = probe.main(["--concurrency", "1"])
        self.assertEqual(code, 1)
        self.assertEqual((settings.apify_token, settings.gemini_api_key, settings.benchmark_analysis_model_name), before)
        stage = [json.loads(line) for line in output.getvalue().splitlines() if '"kind": "stage"' in line][0]
        self.assertEqual((stage["completed"], stage["failed"]), (0, 1))

    def test_overall_deadline_stops_synthetic_wait_promptly(self):
        output = io.StringIO()
        started = time.monotonic()
        with contextlib.redirect_stdout(output):
            code = probe.main(["--concurrency", "1", "2", "--gemini-delay", "5", "--max-seconds", "0.05"])
        self.assertEqual(code, 1)
        self.assertLess(time.monotonic() - started, 1)
        self.assertNotIn('"burst": 2', output.getvalue())

    def test_rejects_invalid_bounds_and_nonfinite_delays(self):
        for args in (["--concurrency", "0"], ["--concurrency", "101"], ["--apify-delay", "nan"], ["--gemini-delay", "inf"], ["--max-seconds", "0"], ["--sample-interval", "2"]):
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                probe.parse_args(args)


if __name__ == "__main__":
    unittest.main()
