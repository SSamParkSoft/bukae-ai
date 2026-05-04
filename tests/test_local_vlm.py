import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from src.pipeline.local_vlm import build_scene_keyframe_packs, summarize_scenes_with_local_vlm
from src.utils.settings import settings


class LocalVlmTest(unittest.TestCase):
    def test_build_scene_keyframe_packs_groups_frames_by_scene(self):
        packs = build_scene_keyframe_packs(
            frame_bank={
                "frames": [
                    {
                        "frame_id": "frame_000001",
                        "scene_number": 1,
                        "timestamp_sec": 0.2,
                        "sampling_reasons": ["hook_dense"],
                        "quality_score": 0.88,
                        "quality_grade": "high",
                    },
                    {
                        "frame_id": "frame_000002",
                        "scene_number": 1,
                        "timestamp_sec": 1.0,
                        "sampling_reasons": ["cut_boundary"],
                        "quality_score": 0.72,
                        "quality_grade": "medium",
                    },
                    {
                        "frame_id": "frame_000003",
                        "scene_number": 2,
                        "timestamp_sec": 3.1,
                        "sampling_reasons": ["cta_candidate"],
                        "quality_score": 0.64,
                        "quality_grade": "medium",
                    },
                ]
            },
            cuts=[
                {"start_time_sec": 0.0, "end_time_sec": 1.5, "duration_sec": 1.5},
                {"start_time_sec": 1.5, "end_time_sec": 4.0, "duration_sec": 2.5},
            ],
            max_keyframes_per_scene=2,
        )

        self.assertEqual(packs["status"], "ready")
        self.assertEqual(len(packs["sceneKeyframePacks"]), 2)
        self.assertEqual(packs["sceneKeyframePacks"][0]["frameIds"], ["frame_000001", "frame_000002"])
        self.assertEqual(packs["sceneKeyframePacks"][1]["frameIds"], ["frame_000003"])

    def test_summarize_scenes_with_local_vlm_uses_heuristic_fallback(self):
        original_enabled = settings.local_vlm_enabled
        original_model_name = settings.local_vlm_model_name
        original_gemini_api_key = settings.gemini_api_key
        try:
            settings.local_vlm_enabled = True
            settings.local_vlm_model_name = "Qwen/Qwen2.5-VL-3B-Instruct"
            settings.gemini_api_key = ""

            payload = summarize_scenes_with_local_vlm(
                scene_keyframe_packs={
                    "sceneKeyframePacks": [
                        {
                            "sceneNumber": 1,
                            "startSec": 0.0,
                            "endSec": 1.5,
                            "keyframes": [
                                {
                                    "frameId": "frame_000001",
                                    "timestampSec": 0.2,
                                    "qualityScore": 0.88,
                                    "qualityGrade": "high",
                                }
                            ],
                        }
                    ]
                },
                cuts=[{"start_time_sec": 0.0, "end_time_sec": 1.5, "duration_sec": 1.5}],
                text_events=[{"start_time_sec": 0.1, "end_time_sec": 1.0, "text": "문제부터 보여줍니다"}],
                object_timeline=[{"timestamp_sec": 0.4, "product_present": True, "person_present": False}],
                clip_classification={"clip_category": "상품홍보"},
                frame_bank={
                    "frames": [
                        {
                            "frame_id": "frame_000001",
                            "local_path": "/tmp/frame_000001.jpg",
                        }
                    ]
                },
            )

            self.assertIn(payload["status"], {"fallback_heuristic", "backend_ready_heuristic", "oom_fallback"})
            self.assertTrue(payload["sceneVisualSummaries"])
            self.assertIn("문제부터 보여줍니다", payload["sceneVisualSummaries"][0]["summary"])
            self.assertEqual(payload["sceneVisualSummaries"][0]["summarySource"], "heuristic_fallback")
            self.assertIn(payload["mode"], {"heuristic_fallback", "backend_stub"})
            self.assertEqual(payload["modelFamily"], "qwen2_5_vl")
            self.assertEqual(payload["sceneCount"], 1)
            self.assertEqual(payload["keyframeCount"], 1)
            self.assertEqual(payload["summaryCount"], 1)
            self.assertGreaterEqual(payload["latencyMs"], 0.0)
            self.assertTrue(payload["heuristicOnly"])
            self.assertEqual(payload["contractVersion"], "2026-04-16.local-vlm-contract.v1")
            self.assertEqual(payload["adapterPlan"]["modelFamily"], "qwen2_5_vl")
            self.assertEqual(payload["adapterPlan"]["scenePromptCount"], 1)
            self.assertEqual(payload["adapterPlan"]["inputImageCount"], 1)
            self.assertTrue(payload["adapterPlan"]["inputTransportReady"])
            self.assertEqual(payload["scenePromptPackets"][0]["promptStyle"], "qwen_scene_fact_extraction")
            self.assertEqual(payload["scenePromptPackets"][0]["inputImageCount"], 1)
            self.assertIn("visual fact extraction", payload["scenePromptPackets"][0]["prompt"])
            self.assertEqual(len(payload["adapterRequests"]), 1)
            self.assertEqual(payload["adapterRequests"][0]["executionMode"], "processor_apply_chat_template")
            self.assertEqual(payload["adapterRequests"][0]["processorInputs"]["images"], ["file:///tmp/frame_000001.jpg"])
            self.assertEqual(
                payload["adapterRequests"][0]["messages"][0]["content"][0],
                {"type": "image", "image": "file:///tmp/frame_000001.jpg"},
            )
            self.assertEqual(payload["adapterRequests"][0]["messages"][0]["content"][-1]["type"], "text")
        finally:
            settings.local_vlm_enabled = original_enabled
            settings.local_vlm_model_name = original_model_name
            settings.gemini_api_key = original_gemini_api_key

    def test_summarize_scenes_with_local_vlm_prefers_gemini_scene_summary(self):
        original_enabled = settings.local_vlm_enabled
        original_model_name = settings.local_vlm_model_name
        original_gemini_api_key = settings.gemini_api_key
        original_max_scenes = settings.benchmark_scene_summary_max_scenes
        temp_image = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False)
        try:
            temp_image.write(b"fake-image-bytes")
            temp_image.close()
            settings.local_vlm_enabled = False
            settings.local_vlm_model_name = "Qwen/Qwen2.5-VL-3B-Instruct"
            settings.gemini_api_key = "test-key"
            settings.benchmark_scene_summary_max_scenes = 12

            with patch(
                "src.agent.llm_client.llm_client.generate_scene_visual_summary_async",
                new=AsyncMock(
                    return_value={
                        "summary": "제품과 자막이 동시에 보여지는 도입 장면입니다.",
                        "hookContribution": "첫 장면에서 문제와 해결 대상을 즉시 보여줍니다.",
                        "dominantVisualLabel": "상품홍보",
                        "evidence": ["제품 클로즈업", "중앙 텍스트"],
                    }
                ),
            ):
                payload = summarize_scenes_with_local_vlm(
                    scene_keyframe_packs={
                        "sceneKeyframePacks": [
                            {
                                "sceneNumber": 1,
                                "startSec": 0.0,
                                "endSec": 1.5,
                                "keyframes": [
                                    {
                                        "frameId": "frame_000001",
                                        "timestampSec": 0.2,
                                        "qualityScore": 0.88,
                                        "qualityGrade": "high",
                                    }
                                ],
                            }
                        ]
                    },
                    cuts=[{"start_time_sec": 0.0, "end_time_sec": 1.5, "duration_sec": 1.5}],
                    text_events=[{"start_time_sec": 0.1, "end_time_sec": 1.0, "text": "문제부터 보여줍니다"}],
                    object_timeline=[{"timestamp_sec": 0.4, "product_present": True, "person_present": False}],
                    clip_classification={"clip_category": "상품홍보"},
                    frame_bank={
                        "frames": [
                            {
                                "frame_id": "frame_000001",
                                "local_path": temp_image.name,
                            }
                        ]
                    },
                )

            self.assertEqual(payload["status"], "ready")
            self.assertEqual(payload["mode"], "gemini_api")
            self.assertEqual(payload["backendType"], "gemini_api")
            self.assertEqual(payload["modelFamily"], "gemini_api")
            self.assertEqual(payload["summaryCount"], 1)
            self.assertGreaterEqual(payload["latencyMs"], 0.0)
            self.assertEqual(payload["sceneVisualSummaries"][0]["summarySource"], "gemini_scene_summary")
            self.assertEqual(payload["sceneVisualSummaries"][0]["dominantVisualLabel"], "상품홍보")
            self.assertEqual(payload["sceneVisualSummaries"][0]["evidence"], ["제품 클로즈업", "중앙 텍스트"])
            self.assertEqual(payload["adapterPlan"]["adapterType"], "gemini_multimodal_json")
            self.assertTrue(payload["adapterPlan"]["inputTransportReady"])
            self.assertEqual(payload["fallbackReason"], "")
        finally:
            settings.local_vlm_enabled = original_enabled
            settings.local_vlm_model_name = original_model_name
            settings.gemini_api_key = original_gemini_api_key
            settings.benchmark_scene_summary_max_scenes = original_max_scenes
            if os.path.exists(temp_image.name):
                os.remove(temp_image.name)

    def test_gemini_scene_summary_samples_representative_scenes(self):
        original_enabled = settings.local_vlm_enabled
        original_model_name = settings.local_vlm_model_name
        original_gemini_api_key = settings.gemini_api_key
        original_max_scenes = settings.benchmark_scene_summary_max_scenes
        temp_images = [tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) for _ in range(16)]
        try:
            for image in temp_images:
                image.write(b"fake-image-bytes")
                image.close()
            settings.local_vlm_enabled = False
            settings.local_vlm_model_name = ""
            settings.gemini_api_key = "test-key"
            settings.benchmark_scene_summary_max_scenes = 6

            scene_packs = []
            frame_bank_frames = []
            cuts = []
            for index, image in enumerate(temp_images, start=1):
                start_sec = float(index - 1)
                end_sec = start_sec + 0.8
                frame_id = f"frame_{index:06d}"
                scene_packs.append(
                    {
                        "sceneNumber": index,
                        "startSec": start_sec,
                        "endSec": end_sec,
                        "keyframes": [
                            {
                                "frameId": frame_id,
                                "timestampSec": start_sec + 0.2,
                                "qualityScore": 0.7,
                                "qualityGrade": "medium",
                            }
                        ],
                    }
                )
                frame_bank_frames.append({"frame_id": frame_id, "local_path": image.name})
                cuts.append({"start_time_sec": start_sec, "end_time_sec": end_sec, "duration_sec": 0.8})

            text_events = [
                {"start_time_sec": 0.1, "end_time_sec": 0.6, "text": "아직도 이렇게 청소하세요?"},
                {"start_time_sec": 7.1, "end_time_sec": 7.6, "text": "구매 전 꼭 확인"},
                {"start_time_sec": 14.1, "end_time_sec": 14.6, "text": "댓글로 문의하세요"},
            ]

            async_mock = AsyncMock(
                side_effect=lambda **kwargs: {
                    "summary": f"Gemini scene {kwargs['scene_number']}",
                    "hookContribution": "대표 씬 근거",
                    "dominantVisualLabel": "상품홍보",
                    "evidence": ["대표 프레임"],
                }
            )
            with patch("src.agent.llm_client.llm_client.generate_scene_visual_summary_async", new=async_mock):
                payload = summarize_scenes_with_local_vlm(
                    scene_keyframe_packs={"sceneKeyframePacks": scene_packs},
                    cuts=cuts,
                    text_events=text_events,
                    object_timeline=[{"timestamp_sec": 8.2, "product_present": True, "object_count": 3}],
                    clip_classification={"clip_category": "상품홍보"},
                    frame_bank={"frames": frame_bank_frames},
                )

            sampling = payload["sceneSummarySampling"]
            self.assertTrue(sampling["enabled"])
            self.assertEqual(sampling["totalSceneCount"], 16)
            self.assertEqual(sampling["selectedSceneCount"], 6)
            self.assertEqual(async_mock.await_count, 6)
            self.assertEqual(len(payload["adapterRequests"]), 6)
            self.assertEqual(payload["adapterPlan"]["scenePromptCount"], 6)
            self.assertEqual(payload["adapterPlan"]["totalScenePromptCount"], 16)
            self.assertEqual(payload["summaryCount"], 16)
            self.assertIn(1, sampling["selectedSceneNumbers"])
            self.assertIn(16, sampling["selectedSceneNumbers"])
            unsampled = [
                summary
                for summary in payload["sceneVisualSummaries"]
                if summary["summarySource"] == "heuristic_unsampled"
            ]
            self.assertTrue(unsampled)
            self.assertFalse(payload["heuristicOnly"])
        finally:
            settings.local_vlm_enabled = original_enabled
            settings.local_vlm_model_name = original_model_name
            settings.gemini_api_key = original_gemini_api_key
            settings.benchmark_scene_summary_max_scenes = original_max_scenes
            for image in temp_images:
                if os.path.exists(image.name):
                    os.remove(image.name)


if __name__ == "__main__":
    unittest.main()
