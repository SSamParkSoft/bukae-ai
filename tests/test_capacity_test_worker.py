from __future__ import annotations

import asyncio
import json
import subprocess
import socket
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
import requests
from google import genai
from google.genai import types

from src.platform.benchmark.gemini_client import initialize_gemini_client, shutdown_gemini_client
from src.platform.benchmark.gemini_video_routing import select_gemini_video_route
from src.platform.capacity_test.worker import (
    DURATION_SEC, FIXTURE_DIR, SOURCE_URL, VIDEO_URI, UnsupportedCapacityCall, fixture_seams,
)
from src.platform.activities.reference_intelligence_activities import (
    analyze_individual_reference, fetch_reference_metadata, cleanup_reference_prepared_source,
)

ANALYSIS_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
SOURCE_ID = "11111111-1111-4111-8111-111111111111"


async def _run_with_gemini_client(coro):
    initialize_gemini_client()
    try:
        return await coro
    finally:
        await shutdown_gemini_client()


class CapacityTestWorkerTest(unittest.TestCase):
    def test_size_probe_uses_real_router_and_other_gets_fail_closed(self):
        probe_kwargs = {"headers": {"Range": "bytes=0-255", "Accept-Encoding": "identity"},
                        "stream": True, "allow_redirects": False, "timeout": (10, 10)}
        with fixture_seams(), patch("builtins.print"):
            route = select_gemini_video_route(uri=VIDEO_URI, timeout_seconds=10)
            self.assertEqual((route.method, route.size_bytes), ("direct", 1_000_000))
            for uri, overrides in ((VIDEO_URI + "?token=other", {}),
                                   (VIDEO_URI, {"headers": {"Range": "bytes=0-999"}}),
                                   (VIDEO_URI, {"stream": False}),
                                   (VIDEO_URI, {"allow_redirects": True}),
                                   (VIDEO_URI, {"params": {"other": "value"}})):
                with self.subTest(uri=uri, overrides=overrides), self.assertRaises(UnsupportedCapacityCall):
                    requests.get(uri, **{**probe_kwargs, **overrides})

    def test_real_metadata_and_activity_parser_match_closed_golden(self):
        async def run():
            metadata = await fetch_reference_metadata({
                "payloadVersion": "reference-metadata.v1", "referenceAnalysisId": ANALYSIS_ID,
                "sourceId": SOURCE_ID, "platform": "TIKTOK", "originalUrl": SOURCE_URL,
                "platformVideoId": "7410000000000000000", "includePreparedSource": True,
            })
            try:
                result = await analyze_individual_reference({
                    "payloadVersion": "reference-individual-analysis.v2", "referenceAnalysisId": ANALYSIS_ID,
                    "sourceId": SOURCE_ID, "referenceMode": "REFERENCE_V1",
                    "preparedSource": metadata["preparedSource"],
                    "source": {"platform": "TIKTOK", "originalUrl": SOURCE_URL},
                })
            finally:
                await cleanup_reference_prepared_source({
                    "schemaVersion": "reference-prepared-source.v1",
                    "referenceAnalysisId": ANALYSIS_ID, "sourceId": SOURCE_ID,
                    "platform": "TIKTOK", "originalUrl": SOURCE_URL,
                    "preparedSource": metadata["preparedSource"],
                })
            return metadata, result

        with patch("builtins.print") as telemetry, fixture_seams():
            metadata, result = asyncio.run(_run_with_gemini_client(run()))
        events = [json.loads(call.args[0]) for call in telemetry.call_args_list]
        providers = [event.get("provider") for event in events]
        self.assertEqual(providers.count("apify_actor"), 1)
        self.assertEqual(providers.count("gemini_generate_content"), 1)
        self.assertEqual(providers.count("apify_cleanup"), 1)
        golden = json.loads((FIXTURE_DIR / "individual-v3-golden.json").read_text())
        self.assertEqual(result["result"], golden)
        self.assertEqual(result["durationSec"], DURATION_SEC)
        self.assertEqual(result["applicationAttempt"], 1)
        self.assertEqual(metadata["durationSec"], DURATION_SEC)
        self.assertEqual(result["schemaVersion"], "reference-analysis-activity-result.v3")

    def test_representative_fixture_shape_size_and_context_binding(self):
        golden = json.loads((FIXTURE_DIR / "individual-v3-golden.json").read_text())
        provider = json.loads((FIXTURE_DIR / "individual-v3-provider.json").read_text())
        for value in (golden, provider):
            byte_count = len(json.dumps(value, ensure_ascii=False).encode("utf-8"))
            self.assertGreaterEqual(byte_count, 9 * 1024)
            self.assertLessEqual(byte_count, 12 * 1024)
            self.assertEqual(len(value["scenes"]), 5)
            self.assertEqual(len(value["frameworkStages"]), 3)
            self.assertEqual(len(value["transcriptSegments"]), 15)
        self.assertEqual([(stage["startSec"], stage["endSec"]) for stage in golden["frameworkStages"]],
                         [(0.0, 28.0), (28.0, 56.0), (56.0, 84.5)])
        self.assertTrue(all(len(stage["transcriptSegmentIds"]) == 5 for stage in golden["frameworkStages"]))
        analysis_id = "66666666-6666-4666-8666-666666666666"
        source_id = "77777777-7777-4777-8777-777777777777"
        with patch("builtins.print"), fixture_seams():
            result = asyncio.run(_run_with_gemini_client(analyze_individual_reference({
                "payloadVersion": "reference-individual-analysis.v2", "referenceAnalysisId": analysis_id,
                "sourceId": source_id, "referenceMode": "REFERENCE_V1",
                "source": {"platform": "TIKTOK", "originalUrl": SOURCE_URL},
            })))
        self.assertEqual(result["referenceAnalysisId"], analysis_id)
        self.assertEqual(result["sourceId"], source_id)
        for stage in result["result"]["frameworkStages"]:
            for evidence in stage["videoEvidence"]:
                self.assertEqual(evidence["referenceAnalysisId"], analysis_id)
                self.assertEqual(evidence["frameworkStageId"], stage["id"])

    def test_unmatched_provider_http_download_and_process_fail_closed(self):
        with fixture_seams(), patch("builtins.print"):
            for method, url in [("POST", "https://api.apify.com/v2/acts/other/run-sync-get-dataset-items"),
                                ("GET", VIDEO_URI), ("DELETE", VIDEO_URI), ("POST", "https://storage.example.test"),
                                ("GET", "https://generativelanguage.googleapis.com")]:
                with self.subTest(method=method, url=url), self.assertRaises(UnsupportedCapacityCall):
                    requests.request(method, url)
            for uri, headers in ((VIDEO_URI, {"Authorization": "Bearer wrong-token"}),
                                 (VIDEO_URI + "?token=capacity-fixture", {"Authorization": "Bearer capacity-fixture"}),
                                 ("https://api.apify.com/v2/key-value-stores/OTHER/records/video.mp4", {"Authorization": "Bearer capacity-fixture"})):
                with self.subTest(uri=uri, headers=headers), self.assertRaises(UnsupportedCapacityCall):
                    requests.delete(uri, headers=headers)
            with self.assertRaises(UnsupportedCapacityCall):
                httpx.get("https://example.test")
            async def async_http():
                async with httpx.AsyncClient() as client:
                    await client.get("https://example.test")
            with self.assertRaises(UnsupportedCapacityCall):
                asyncio.run(async_http())
            with socket.socket() as sock, self.assertRaises(UnsupportedCapacityCall):
                sock.connect(("127.0.0.1", 443))
            with self.assertRaises(UnsupportedCapacityCall):
                subprocess.run(["ffprobe", SOURCE_URL])
            with self.assertRaises(UnsupportedCapacityCall):
                requests.post("https://api.apify.com/v2/acts/apidojo~tiktok-scraper-api/run-sync-get-dataset-items",
                              json={"startUrls": ["https://www.tiktok.com/@other/video/7410000000000000001"], "maxItems": 1})
            client = genai.Client(api_key="fixture")
            try:
                with self.assertRaises(UnsupportedCapacityCall):
                    client.models.generate_content(model="fixture", contents="unsupported",
                                                   config=types.GenerateContentConfig())
            finally:
                client.close()

    def test_unique_fixture_sources_keep_real_metadata_routing(self):
        async def run():
            outputs = []
            for suffix in ("7410000000000000001", "7410000000000000002"):
                outputs.append(await fetch_reference_metadata({
                    "payloadVersion": "reference-metadata.v1", "referenceAnalysisId": ANALYSIS_ID,
                    "sourceId": SOURCE_ID, "platform": "TIKTOK", "platformVideoId": suffix,
                    "originalUrl": "https://www.tiktok.com/@capacity_fixture/video/" + suffix,
                }))
            return outputs
        with patch("builtins.print"), fixture_seams():
            outputs = asyncio.run(run())
        self.assertNotEqual(outputs[0]["originalUrl"], outputs[1]["originalUrl"])
        self.assertEqual([item["durationSec"] for item in outputs], [DURATION_SEC, DURATION_SEC])

    def test_raw_openai_response_binds_actual_request_ids(self):
        from src.platform.reference_ideation.activities import analyze_reference_ideation
        source_ids = ["44444444-4444-4444-8444-444444444444", "55555555-5555-4555-8555-555555555555"]
        summary = json.loads((FIXTURE_DIR / "individual-v3-golden.json").read_text())["videoSummary"]
        payload = {
            "schemaVersion": "reference-ideation-input.v1", "contractVersion": "reference-ideation.v1",
            "referenceIdeationId": "33333333-3333-4333-8333-333333333333", "sourceIds": source_ids,
            "sources": [{"sourceId": sid, "referenceAnalysisId": ANALYSIS_ID, "videoSummary": summary}
                        for sid in source_ids], "workflowId": "capacity-fixture-workflow", "runId": "capacity-run",
        }
        with patch("builtins.print") as telemetry, fixture_seams():
            result = asyncio.run(analyze_reference_ideation(payload))
        self.assertEqual(result["sourceIds"], source_ids)
        self.assertEqual(result["result"]["ideas"][0]["topicSourceId"], source_ids[0])
        self.assertEqual(result["result"]["ideas"][0]["styleSourceId"], source_ids[1])
        self.assertEqual(result["result"]["ideas"][1]["topicSourceId"], source_ids[1])
        events = [json.loads(call.args[0]) for call in telemetry.call_args_list]
        self.assertEqual(sum(event.get("provider") == "openai_responses_create" for event in events), 1)
        self.assertEqual(result["schemaVersion"], "reference-ideation-activity-result.v1")

    def test_openai_repair_and_unmatched_prompt_fail_closed(self):
        from src.agent.openai_client import OpenAIReferenceIdeationClient
        from src.platform.reference_ideation.runtime import reference_ideation_response_schema
        async def run():
            await OpenAIReferenceIdeationClient().generate_json_structured_async(
                system_instruction="fixture", prompt="unsupported repair prompt",
                schema=reference_ideation_response_schema(), model_name="gpt-5.6-sol",
            )
        with patch("builtins.print"), fixture_seams(), self.assertRaises(UnsupportedCapacityCall):
            asyncio.run(run())

    def test_delay_must_be_finite_nonnegative(self):
        for value in ["-1", "nan", "inf", "garbage"]:
            with self.subTest(value=value), patch.dict("os.environ", {"CAPACITY_TEST_APIFY_DELAY_SECONDS": value}):
                with self.assertRaises(ValueError), fixture_seams():
                    pass

    def test_normal_worker_does_not_import_capacity_module(self):
        root = Path(__file__).resolve().parents[1]
        completed = subprocess.run([
            sys.executable, "-c",
            "import sys; import src.platform.temporal_worker; "
            "assert not any(k.startswith('src.platform.capacity_test') for k in sys.modules); "
            "print('normal_worker_import_clean')",
        ], cwd=root, capture_output=True, text=True, check=True)
        self.assertIn("normal_worker_import_clean", completed.stdout)


if __name__ == "__main__":
    unittest.main()
