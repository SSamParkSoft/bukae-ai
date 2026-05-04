import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from src.platform.benchmark.benchmark_deep_dive_engine import (
    _build_cache_key,
    _hash_payload,
    build_grounded_deep_dive_analysis,
)


class BenchmarkDeepDiveEngineTest(unittest.TestCase):
    def test_deep_dive_cache_key_uses_source_and_evidence_not_submission_id(self):
        source_url = "https://www.youtube.com/shorts/abcd1234"
        evidence_hash = _hash_payload({"hook": "문제 제기", "scenes": [1, 2, 3]})
        first_key = _build_cache_key(
            source_url=source_url,
            platform_type="YOUTUBE",
            prompt_version="2026.05.deep-dive.compact.v3",
            model_name="gemini-3-flash-preview",
            compact_evidence_hash=evidence_hash,
        )
        second_key = _build_cache_key(
            source_url=source_url,
            platform_type="youtube",
            prompt_version="2026.05.deep-dive.compact.v3",
            model_name="gemini-3-flash-preview",
            compact_evidence_hash=evidence_hash,
        )
        changed_evidence_key = _build_cache_key(
            source_url=source_url,
            platform_type="YOUTUBE",
            prompt_version="2026.05.deep-dive.compact.v3",
            model_name="gemini-3-flash-preview",
            compact_evidence_hash=_hash_payload({"hook": "결과 선공개", "scenes": [1, 2, 3]}),
        )

        self.assertEqual(first_key, second_key)
        self.assertNotEqual(first_key, changed_evidence_key)

    def test_returns_disabled_payload_when_feature_is_off(self):
        with patch("src.platform.benchmark.benchmark_deep_dive_engine.settings.benchmark_deep_dive_llm_enabled", False):
            result = asyncio.run(
                build_grounded_deep_dive_analysis(
                    benchmark_submission_id="benchmark-1",
                    source_url="https://www.youtube.com/shorts/abcd1234",
                    platform_type="YOUTUBE",
                    benchmark_profile={},
                    benchmark_breakdown={},
                    content_classification={},
                    clip_classification={},
                    analysis_evidence_summary={},
                    transcript_segments=[],
                    text_events=[],
                )
            )

        self.assertEqual(result["status"], "DISABLED")
        self.assertEqual(result["disabled_reason"], "llm_disabled")

    def test_builds_grounded_payload_with_prompt_metadata(self):
        mock_result = {
            "schema_version": "2026.04.deep-dive.v2",
            "intrinsic_analysis": {
                "analysis_summary_long": "긴 분석",
                "hook_breakdown": "훅 분석",
                "plot_breakdown": "플롯 분석",
                "editing_breakdown": "편집 분석",
                "target_audience_profile": "청소를 자주 하는 40~50대 주부",
                "target_audience_keywords": ["40~50대", "주부", "청소 관심층"],
                "viral_point_breakdown": "짧은 자막 강조와 전후 비교가 반응을 만듭니다.",
                "viral_point_cards": [
                    {
                        "title": "문제 공감 훅",
                        "mechanism": "불편함을 확인하려는 자기진단 욕구",
                        "summary": "초반 질문형 자막이 시청자의 상황 대입을 만듭니다.",
                        "evidence": "hook OCR에 '먼저 문제부터'가 확인됩니다.",
                    }
                ],
                "audience_and_viral_breakdown": "타겟 분석",
                "scene_narratives": [],
            },
            "trend_overlay": {
                "trend_summary": "트렌드 요약",
                "format_context": "포맷 맥락",
                "hook_trend_context": "훅 트렌드",
                "editing_trend_context": "편집 트렌드",
                "cta_trend_context": "CTA 트렌드",
                "audience_trend_context": "오디언스 트렌드",
            },
            "grounding": {
                "queries": ["query 1"],
                "sources": [
                    {
                        "title": "source",
                        "url": "https://example.com",
                        "publisher": "Example",
                        "published_at": "2026-04-01",
                        "reason_used": "trend validation",
                    }
                ],
                "grounded_claims": [
                    {
                        "claim": "latest trend",
                        "source_urls": ["https://example.com"],
                        "confidence_note": "high",
                    }
                ],
            },
            "final_deep_dive": {
                "analysis_summary_long": "최종 분석 요약",
                "benchmark_deep_dive_long": "최종 딥다이브",
                "applied_takeaways": ["takeaway 1"],
            },
        }

        with patch("src.platform.benchmark.benchmark_deep_dive_engine.settings.benchmark_deep_dive_llm_enabled", True), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine.settings.vertex_ai_enabled", False), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine.settings.gemini_api_key", "test-key"), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine.settings.benchmark_deep_dive_cache_enabled", False), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine.llm_client.resolve_prompt_version", return_value="2026.04.deep-dive.v2"), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine.llm_client.load_prompt", return_value={
                 "system_instruction": "system",
                 "prompt_template": "source={source_url}\nclip={clip_evidence_summary_dump}\nobjects={object_evidence_summary_dump}\nocr={ocr_timeline_summary_dump}\nqueries={grounding_query_hints_dump}",
             }), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine.llm_client.generate_grounded_json_structured_async", new=AsyncMock(return_value=mock_result)) as mocked_call:
            result = asyncio.run(
                build_grounded_deep_dive_analysis(
                    benchmark_submission_id="benchmark-1",
                    source_url="https://www.youtube.com/shorts/abcd1234",
                    platform_type="YOUTUBE",
                    benchmark_profile={"hook_summary": "문제 제기형 훅"},
                    benchmark_breakdown={
                        "overview": {"hook_strategy": "문제 제기형 훅"},
                        "scenes": [
                            {
                                "scene_number": 1,
                                "scene_role": "hook",
                                "object_summary": "제품/핸드헬드 오브젝트는 1개 프레임에서 보이고 최대 비중은 0.24입니다.",
                            }
                        ],
                        "scene_evidence": [
                            {
                                "scene_number": 1,
                                "object_events": [
                                    {
                                        "timestamp_sec": 0.6,
                                        "person_present": False,
                                        "product_present": True,
                                        "person_ratio": 0.0,
                                        "product_ratio": 0.24,
                                    }
                                ],
                            }
                        ],
                    },
                    content_classification={"content_category": "상품홍보"},
                    clip_classification={
                        "clip_category": "상품홍보",
                        "clip_confidence": 0.88,
                        "clip_frame_count": 6,
                        "clip_evidence_summary": {
                            "dominant_label": "상품홍보",
                            "dominant_frame_count": 4,
                            "hook_frame_count": 2,
                            "cta_frame_count": 1,
                            "scene_label_summaries": [
                                {
                                    "scene_number": 1,
                                    "dominant_label": "상품홍보",
                                    "summary_line": "1번 씬은 대표 프레임 2장 중 2장이 '상품홍보'로 읽힙니다.",
                                }
                            ],
                            "visual_motif_clusters": [
                                {
                                    "label": "상품홍보",
                                    "frame_count": 4,
                                    "scene_numbers": [1],
                                    "summary_line": "'상품홍보' 모티프가 4개 프레임에서 반복되며 1개 구간에 걸쳐 이어집니다.",
                                }
                            ],
                            "representative_frames": [
                                {"timestamp_sec": 0.6, "top_label": "상품홍보", "top_confidence": 0.91},
                            ],
                            "summary_line": "대표 프레임 6장 중 4장이 '상품홍보'로 수렴했습니다.",
                        },
                    },
                    analysis_evidence_summary={"retention_hint": "첫 3초 시선 정지"},
                    transcript_segments=[],
                    text_events=[
                        {
                            "text": "먼저 문제부터",
                            "emphasis": "hook",
                            "duration_sec": 0.7,
                            "area_ratio_max": 0.13,
                            "large_text": True,
                        },
                        {
                            "text": "지금 30% 할인 확인",
                            "emphasis": "cta",
                            "duration_sec": 0.9,
                            "area_ratio_max": 0.1,
                            "large_text": True,
                            "has_number": True,
                            "number_tokens": ["30%"],
                        },
                    ],
                )
            )

        self.assertEqual(result["status"], "COMPLETED")
        self.assertEqual(result["prompt_version"], "2026.04.deep-dive.v2")
        self.assertTrue(result["query_hints"])
        self.assertEqual(result["cache_status"], "MISS")
        self.assertEqual(result["intrinsic_analysis"]["target_audience_profile"], "청소를 자주 하는 40~50대 주부")
        self.assertEqual(result["intrinsic_analysis"]["target_audience_keywords"], ["40~50대", "주부", "청소 관심층"])
        self.assertEqual(result["intrinsic_analysis"]["viral_point_cards"][0]["title"], "문제 공감 훅")
        self.assertIn("자기진단 욕구", result["intrinsic_analysis"]["viral_point_cards"][0]["mechanism"])
        mocked_call.assert_awaited_once()
        prompt = mocked_call.await_args.kwargs["prompt"]
        self.assertIn("\"hook_event_count\": 1", prompt)
        self.assertIn("\"dominant_label\": \"상품홍보\"", prompt)
        self.assertIn("\"scene_object_summaries\"", prompt)
        self.assertIn("\"max_text_area_ratio\": 0.13", prompt)
        self.assertIn("\"number_tokens\"", prompt)
        self.assertIn("\"scene_label_summaries\"", prompt)
        self.assertIn("제품/핸드헬드 오브젝트는 1개 프레임", prompt)
        self.assertIn("지금 30% 할인 확인", prompt)
        self.assertIn("초반 자막도 강하게 개입합니다.", result["intrinsic_analysis"]["hook_breakdown"])
        self.assertIn("대형 자막 이벤트", result["intrinsic_analysis"]["hook_breakdown"])
        self.assertIn("시각 프레임 기준으로는 '상품홍보' 문법이 우세합니다.", result["intrinsic_analysis"]["editing_breakdown"])
        self.assertIn("씬 단위로도 1개 구간 라벨이 정리되며", result["intrinsic_analysis"]["editing_breakdown"])
        self.assertIn("오브젝트 타임라인 기준으로는", result["intrinsic_analysis"]["editing_breakdown"])
        self.assertIn("마지막에는 '지금 30% 할인 확인'", result["final_deep_dive"]["analysis_summary_long"])

    def test_deep_dive_prompt_uses_compact_natural_language_evidence_instead_of_raw_scene_payload(self):
        mock_result = {
            "schema_version": "2026.04.deep-dive.v2",
            "intrinsic_analysis": {
                "analysis_summary_long": "compact analysis",
                "hook_breakdown": "hook",
                "plot_breakdown": "plot",
                "editing_breakdown": "editing",
                "target_audience_profile": "간편식 관심층",
                "target_audience_keywords": ["간편식", "레시피"],
                "viral_point_breakdown": "viral",
                "viral_point_cards": [],
                "audience_and_viral_breakdown": "audience",
                "scene_narratives": [],
            },
            "trend_overlay": {},
            "grounding": {"queries": [], "sources": [], "grounded_claims": []},
            "final_deep_dive": {
                "analysis_summary_long": "compact summary",
                "benchmark_deep_dive_long": "compact long",
                "applied_takeaways": ["takeaway"],
            },
        }
        heavy_frame_payload = "RAW_FRAME_PAYLOAD_SHOULD_NOT_APPEAR" * 200
        scenes = [
            {
                "scene_number": index + 1,
                "scene_role": "hook" if index == 0 else ("cta" if index == 31 else "body"),
                "time_range": f"{index}.0s - {index + 1}.0s",
                "visual_summary": f"{index + 1}번 씬 핵심 요약",
                "why_it_works": f"{index + 1}번 씬 작동 이유",
                "transfer_note": f"{index + 1}번 씬 전환 메모",
                "subtitle_texts": [f"{index + 1}번 자막"],
                "narration_excerpt": f"{index + 1}번 대사",
                "frame_bank_frames": [{"raw": heavy_frame_payload}],
                "object_events": [{"raw": heavy_frame_payload}],
            }
            for index in range(32)
        ]

        with patch("src.platform.benchmark.benchmark_deep_dive_engine.settings.benchmark_deep_dive_llm_enabled", True), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine.settings.vertex_ai_enabled", False), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine.settings.gemini_api_key", "test-key"), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine.settings.benchmark_deep_dive_cache_enabled", False), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine.llm_client.resolve_prompt_version", return_value="2026.05.deep-dive.compact.v3"), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine.llm_client.load_prompt", return_value={
                 "system_instruction": "system",
                 "prompt_template": "compact={benchmark_compact_evidence_dump}",
             }), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine.llm_client.generate_grounded_json_structured_async", new=AsyncMock(return_value=mock_result)) as mocked_call:
            result = asyncio.run(
                build_grounded_deep_dive_analysis(
                    benchmark_submission_id="benchmark-compact",
                    source_url="https://www.youtube.com/shorts/compact",
                    platform_type="YOUTUBE",
                    benchmark_profile={"hook_summary": "결과 선공개 훅"},
                    benchmark_breakdown={
                        "overview": {"core_summary": "핵심 구조", "hook_strategy": "결과 선공개"},
                        "scenes": scenes,
                    },
                    content_classification={"content_category": "상품홍보"},
                    clip_classification={"clip_category": "상품홍보", "clip_evidence_summary": {}},
                    analysis_evidence_summary={"headline": "핵심 자연어 요약"},
                    transcript_segments=[
                        {"start": index, "end": index + 1, "text": f"{index}번 대표 대사"}
                        for index in range(20)
                    ],
                    text_events=[
                        {"text": f"{index}번 대표 OCR", "emphasis": "body"}
                        for index in range(20)
                    ],
                )
            )

        prompt = mocked_call.await_args.kwargs["prompt"]
        self.assertIn("benchmark_profile", prompt)
        self.assertIn("representative_scenes", prompt)
        self.assertIn("핵심 자연어 요약", prompt)
        self.assertNotIn("RAW_FRAME_PAYLOAD_SHOULD_NOT_APPEAR", prompt)
        self.assertNotIn("frame_bank_frames", prompt)
        self.assertNotIn("object_events", prompt)
        self.assertGreater(result["llm_input_metrics"]["compact_scene_count"], 0)
        self.assertLess(result["llm_input_metrics"]["compact_scene_count"], 9)
        self.assertLess(result["llm_input_metrics"]["compact_evidence_length"], 30000)

    def test_returns_failed_payload_with_intrinsic_fallback(self):
        with patch("src.platform.benchmark.benchmark_deep_dive_engine.settings.benchmark_deep_dive_llm_enabled", True), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine.settings.vertex_ai_enabled", False), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine.settings.gemini_api_key", "test-key"), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine.settings.benchmark_deep_dive_cache_enabled", False), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine.llm_client.resolve_prompt_version", return_value="2026.04.deep-dive.v2"), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine.llm_client.load_prompt", return_value={
                 "system_instruction": "system",
                 "prompt_template": "source={source_url}",
             }), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine.llm_client.generate_grounded_json_structured_async", new=AsyncMock(side_effect=RuntimeError("grounding failed"))):
            result = asyncio.run(
                build_grounded_deep_dive_analysis(
                    benchmark_submission_id="benchmark-2",
                    source_url="https://www.youtube.com/shorts/abcd1234",
                    platform_type="YOUTUBE",
                    benchmark_profile={"hook_summary": "문제 제기형 훅"},
                    benchmark_breakdown={
                        "overview": {
                            "core_summary": "핵심 요약",
                            "hook_strategy": "문제 제기형 훅",
                            "story_structure": "hook > proof > cta",
                        },
                        "scenes": [
                            {
                                "scene_number": 1,
                                "scene_role": "hook",
                                "time_range": "00.00s - 03.00s",
                                "visual_summary": "도입 훅 장면",
                                "why_it_works": "초반 시선 정지",
                                "transfer_note": "첫 컷 안에 문제를 넣기",
                                "subtitle_texts": ["문제 제기"],
                                "narration_excerpt": "이거 아직도 불편하세요?",
                                "object_summary": "인물은 1개 프레임에서 보이고 최대 화면 비중은 0.31입니다.",
                            }
                        ],
                        "scene_evidence": [
                            {
                                "scene_number": 1,
                                "object_events": [
                                    {
                                        "timestamp_sec": 0.8,
                                        "person_present": True,
                                        "product_present": False,
                                        "person_ratio": 0.31,
                                        "product_ratio": 0.0,
                                    }
                                ],
                            }
                        ],
                    },
                    content_classification={"content_category": "상품홍보"},
                    clip_classification={
                        "clip_category": "상품홍보",
                        "clip_confidence": 0.77,
                        "clip_frame_count": 5,
                        "clip_evidence_summary": {
                            "dominant_label": "상품홍보",
                            "dominant_frame_count": 3,
                            "hook_frame_count": 1,
                            "cta_frame_count": 1,
                            "scene_label_summaries": [
                                {
                                    "scene_number": 1,
                                    "dominant_label": "상품홍보",
                                    "summary_line": "1번 씬은 대표 프레임 1장 중 1장이 '상품홍보'로 읽힙니다.",
                                }
                            ],
                            "visual_motif_clusters": [
                                {
                                    "label": "상품홍보",
                                    "frame_count": 3,
                                    "scene_numbers": [1],
                                    "summary_line": "'상품홍보' 모티프가 3개 프레임에서 반복되며 1개 구간에 걸쳐 이어집니다.",
                                }
                            ],
                            "representative_frames": [
                                {"timestamp_sec": 0.8, "top_label": "상품홍보", "top_confidence": 0.88},
                            ],
                            "summary_line": "대표 프레임 5장 중 3장이 '상품홍보'로 수렴했습니다.",
                        },
                    },
                    analysis_evidence_summary={"retention_hint": "첫 3초 시선 정지"},
                    transcript_segments=[],
                    text_events=[
                        {
                            "text": "문제부터 짚어볼게요",
                            "emphasis": "hook",
                            "duration_sec": 0.8,
                            "area_ratio_max": 0.09,
                            "large_text": True,
                        },
                        {
                            "text": "지금 바로 15초 확인",
                            "emphasis": "cta",
                            "duration_sec": 1.1,
                            "has_number": True,
                            "number_tokens": ["15초"],
                        },
                    ],
                )
            )

        self.assertEqual(result["status"], "FAILED")
        self.assertIn("핵심 요약", result["final_deep_dive"]["analysis_summary_long"])
        self.assertTrue(result["final_deep_dive"]["applied_takeaways"])
        self.assertEqual(result["intrinsic_analysis"]["target_audience_profile"], "")
        self.assertIn("반응 포인트", result["intrinsic_analysis"]["viral_point_breakdown"])
        self.assertTrue(result["intrinsic_analysis"]["viral_point_cards"])
        self.assertIn("초반 자막도 강하게 개입합니다.", result["intrinsic_analysis"]["hook_breakdown"])
        self.assertIn("초반 훅 오브젝트 근거", result["intrinsic_analysis"]["hook_breakdown"])
        self.assertIn("시각 프레임 기준으로는 '상품홍보' 문법이 우세합니다.", result["final_deep_dive"]["benchmark_deep_dive_long"])
        self.assertIn("씬 단위로도 1개 구간 라벨이 정리되며", result["final_deep_dive"]["benchmark_deep_dive_long"])
        self.assertIn("오브젝트 타임라인 기준으로는", result["final_deep_dive"]["benchmark_deep_dive_long"])
        self.assertIn("지금 바로 15초 확인", result["final_deep_dive"]["benchmark_deep_dive_long"])
        self.assertIn("숫자 강조 자막 이벤트", result["final_deep_dive"]["benchmark_deep_dive_long"])

    def test_uses_cached_payload_when_available(self):
        cached_payload = {
            "schema_version": "2026.04.deep-dive.v2",
            "status": "COMPLETED",
            "intrinsic_analysis": {
                "analysis_summary_long": "cached summary",
                "hook_breakdown": "",
                "plot_breakdown": "",
                "editing_breakdown": "",
                "target_audience_profile": "구매 검토층",
                "viral_point_breakdown": "실사용 후기 자막이 반응을 만든다.",
                "audience_and_viral_breakdown": "",
                "scene_narratives": [],
            },
            "trend_overlay": {
                "trend_summary": "",
                "format_context": "",
                "hook_trend_context": "",
                "editing_trend_context": "",
                "cta_trend_context": "",
                "audience_trend_context": "",
            },
            "grounding": {"queries": [], "sources": [], "grounded_claims": []},
            "final_deep_dive": {
                "analysis_summary_long": "cached summary",
                "benchmark_deep_dive_long": "",
                "applied_takeaways": [],
            },
        }

        with patch("src.platform.benchmark.benchmark_deep_dive_engine.settings.benchmark_deep_dive_llm_enabled", True), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine.settings.vertex_ai_enabled", False), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine.settings.gemini_api_key", "test-key"), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine.llm_client.resolve_prompt_version", return_value="2026.04.deep-dive.v2"), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine.llm_client.load_prompt", return_value={
                 "system_instruction": "system",
                 "prompt_template": "source={source_url}",
             }), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine._load_cached_payload", return_value=dict(cached_payload)), \
             patch("src.platform.benchmark.benchmark_deep_dive_engine.llm_client.generate_grounded_json_structured_async", new=AsyncMock()) as mocked_call:
            result = asyncio.run(
                build_grounded_deep_dive_analysis(
                    benchmark_submission_id="benchmark-3",
                    source_url="https://www.youtube.com/shorts/abcd1234",
                    platform_type="YOUTUBE",
                    benchmark_profile={},
                    benchmark_breakdown={},
                    content_classification={},
                    clip_classification={},
                    analysis_evidence_summary={},
                    transcript_segments=[],
                    text_events=[],
                )
            )

        self.assertEqual(result["cache_status"], "HIT")
        self.assertEqual(result["final_deep_dive"]["analysis_summary_long"], "cached summary")
        self.assertEqual(result["intrinsic_analysis"]["target_audience_profile"], "구매 검토층")
        mocked_call.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
