from pathlib import Path
from types import SimpleNamespace

from src.utils.settings import Settings
from src.platform.generation.reference_captures import (
    attach_reference_captures_to_generation_result,
    build_reference_capture_storage_key,
    calculate_reference_capture_limit,
    format_capture_label,
    materialize_scene_reference_captures,
    resolve_reference_capture_source,
    resolve_scene_time_window,
    select_capture_timestamps,
    select_valid_reference_timestamps,
)


def test_reference_capture_settings_default_on(monkeypatch):
    monkeypatch.delenv("GENERATION_REFERENCE_CAPTURES_ENABLED", raising=False)
    monkeypatch.delenv("GENERATION_REFERENCE_CAPTURE_MAX_PER_SCENE", raising=False)

    config = Settings(_env_file=None)

    assert config.generation_reference_captures_enabled is True
    assert config.generation_reference_capture_max_per_scene == 4


def test_reference_capture_settings_env_override(monkeypatch):
    monkeypatch.setenv("GENERATION_REFERENCE_CAPTURES_ENABLED", "true")
    monkeypatch.setenv("GENERATION_REFERENCE_CAPTURE_MAX_PER_SCENE", "3")

    config = Settings(_env_file=None)

    assert config.generation_reference_captures_enabled is True
    assert config.generation_reference_capture_max_per_scene == 3


def test_reference_captures_default_disabled():
    config = SimpleNamespace(
        generation_reference_captures_enabled=False,
        generation_reference_capture_max_per_scene=4,
    )
    calls = []

    captures = materialize_scene_reference_captures(
        source="source.mp4",
        project_id="project-1",
        generation_request_id="generation-1",
        scene={"start_time_sec": 12, "end_time_sec": 22},
        scene_number=1,
        config=config,
        extractor=lambda *_args: calls.append("extract"),
        uploader=lambda *_args: "https://example.test/capture.webp",
    )

    assert captures == []
    assert calls == []


def test_reference_capture_limit_scales_by_scene_duration():
    assert calculate_reference_capture_limit(0.1) == 1
    assert calculate_reference_capture_limit(2.5) == 2
    assert calculate_reference_capture_limit(2.6) == 2
    assert calculate_reference_capture_limit(5.0) == 3
    assert calculate_reference_capture_limit(5.1) == 3
    assert calculate_reference_capture_limit(7.6) == 4
    assert calculate_reference_capture_limit(10.0) == 4
    assert calculate_reference_capture_limit(20.0) == 4


def test_select_capture_timestamps_for_long_scene_fallback():
    assert select_capture_timestamps(12.0, 22.0, max_captures=4) == [14.0, 16.0, 18.0, 20.0]


def test_select_capture_timestamps_caps_short_scene():
    assert select_capture_timestamps(0.0, 3.0, max_captures=2) == [1.0, 2.0]
    assert select_capture_timestamps(3.0, 3.0, max_captures=4) == []


def test_ai_reference_capture_hints_are_primary_and_limited():
    scene = {"scene_id": "scene-1", "time_range": {"start_sec": 10.0, "end_sec": 20.0, "duration_sec": 10.0}}
    hints = [
        {"timestamp_sec": 11.0, "reason": "first valid"},
        {"timestamp_sec": 12.0, "reason": "second valid"},
        {"timestamp_sec": 21.0, "reason": "outside"},
    ]

    timestamps = select_valid_reference_timestamps(scene, hints)

    assert [item.timestamp_sec for item in timestamps] == [11.0, 12.0]
    assert [item.reason for item in timestamps] == ["first valid", "second valid"]
    assert [item.source for item in timestamps] == ["ai", "ai"]


def test_reference_capture_fallback_only_when_ai_hints_are_empty_or_invalid():
    scene = {"scene_id": "scene-1", "time_range": {"start_sec": 10.0, "end_sec": 20.0, "duration_sec": 10.0}}

    timestamps = select_valid_reference_timestamps(scene, [{"timestamp_sec": 99.0, "reason": "outside"}])

    assert [item.timestamp_sec for item in timestamps] == [12.0, 14.0, 16.0, 18.0]
    assert all(item.source == "fallback" for item in timestamps)


def test_reference_capture_hint_at_scene_end_uses_interior_fallback():
    scene = {"scene_id": "scene-1", "time_range": {"start_sec": 90.0, "end_sec": 95.0}}

    timestamps = select_valid_reference_timestamps(
        scene,
        [{"timestamp_sec": 95.0, "reason": "belongs to the next half-open window"}],
    )

    assert [item.timestamp_sec for item in timestamps] == [91.25, 92.5, 93.75]
    assert all(90.0 <= item.timestamp_sec < 95.0 for item in timestamps)
    assert all(item.source == "fallback" for item in timestamps)


def test_reference_capture_counts_are_summed_from_actual_scene_lengths():
    scenes = [
        {"time_range": "0.0s - 5.0s"},
        {"time_range": "5.0s - 15.0s"},
        {"time_range": "15.0s - 17.0s"},
    ]

    captures_by_scene = [select_valid_reference_timestamps(scene) for scene in scenes]

    assert [len(captures) for captures in captures_by_scene] == [3, 4, 1]
    assert sum(map(len, captures_by_scene)) == 8
    assert all(
        start <= capture.timestamp_sec < end
        for scene, captures in zip(scenes, captures_by_scene)
        for capture in captures
        for start, end in [resolve_scene_time_window(scene)]
    )


def test_format_capture_label():
    assert format_capture_label(1.2) == "00:01"
    assert format_capture_label(62.0) == "01:02"


def test_build_reference_capture_storage_key_sanitizes_path_parts():
    assert build_reference_capture_storage_key(
        project_id="project/1",
        generation_request_id="generation:2",
        scene_number=3,
        capture_index=4,
    ) == "projects/project-1/generations/generation-2/reference-captures/scene-003-04.webp"


def test_materialize_scene_reference_captures_uploads_images():
    config = SimpleNamespace(
        generation_reference_captures_enabled=True,
        generation_reference_capture_max_per_scene=3,
    )
    extracted = []
    uploaded = []

    def extractor(source: str, timestamp_sec: float, output_path: Path) -> None:
        extracted.append((source, timestamp_sec, output_path.name))
        output_path.write_bytes(b"webp")

    def uploader(local_path: Path, storage_key: str, content_type: str) -> str:
        uploaded.append((local_path.name, storage_key, content_type))
        return f"https://storage.test/{storage_key}"

    captures = materialize_scene_reference_captures(
        source="source.mp4",
        project_id="project-1",
        generation_request_id="generation-1",
        scene={
            "start_time_sec": 3,
            "end_time_sec": 12,
            "source_scene_ids": ["source_scene_2", "source_scene_3"],
            "source_time_range": "3.0s - 12.0s",
        },
        scene_number=2,
        config=config,
        extractor=extractor,
        uploader=uploader,
    )

    assert [capture["label"] for capture in captures] == ["00:05", "00:08", "00:10"]
    assert len(extracted) == 3
    assert len(uploaded) == 3
    assert captures[0]["image_path"].endswith("scene-002-01.webp")
    assert captures[0]["image_url"].endswith("scene-002-01.webp")
    assert captures[0]["source_scene_ids"] == ["source_scene_2", "source_scene_3"]
    assert captures[0]["source_time_range"] == "3.0s - 12.0s"


def test_materialize_scene_reference_captures_reads_generation_time_range():
    config = SimpleNamespace(
        generation_reference_captures_enabled=True,
        generation_reference_capture_max_per_scene=4,
    )
    extracted = []

    captures = materialize_scene_reference_captures(
        source="source.mp4",
        project_id="project-1",
        generation_request_id="generation-1",
        scene={"time_range": "0.0s − 2.0s", "duration_sec": 2.0},
        scene_number=1,
        config=config,
        extractor=lambda _source, timestamp, output_path: (
            extracted.append(timestamp),
            output_path.write_bytes(b"webp"),
        ),
        uploader=lambda _path, key, _content_type: f"https://storage.test/{key}",
    )

    assert extracted == [1.0]
    assert [capture["label"] for capture in captures] == ["00:01"]


def test_materialize_scene_reference_captures_reads_authoritative_source_time_range():
    config = SimpleNamespace(
        generation_reference_captures_enabled=True,
        generation_reference_capture_max_per_scene=4,
    )
    extracted = []

    captures = materialize_scene_reference_captures(
        source="source.mp4",
        project_id="project-1",
        generation_request_id="generation-1",
        scene={
            "time_range": "0.0s - 2.0s",
            "source_time_range": "10.0s - 12.0s",
            "duration_sec": 2.0,
            "source_scene_ids": ["source_scene_1"],
        },
        scene_number=1,
        config=config,
        extractor=lambda _source, timestamp, output_path: (
            extracted.append(timestamp),
            output_path.write_bytes(b"webp"),
        ),
        uploader=lambda _path, key, _content_type: f"https://storage.test/{key}",
    )

    assert extracted == [11.0]
    assert captures[0]["source_time_range"] == "10.0s - 12.0s"


def test_materialize_scene_reference_captures_preserves_source_timestamps_after_sixty_seconds():
    config = SimpleNamespace(
        generation_reference_captures_enabled=True,
        generation_reference_capture_max_per_scene=4,
        generation_reference_capture_seconds_per_image=2.5,
    )
    extracted = []

    captures = materialize_scene_reference_captures(
        source="source.mp4",
        project_id="project-1",
        generation_request_id="generation-1",
        scene={"time_range": "90.0s - 95.0s", "duration_sec": 5.0},
        scene_number=18,
        config=config,
        extractor=lambda _source, timestamp, output_path: (
            extracted.append(timestamp),
            output_path.write_bytes(b"webp"),
        ),
        uploader=lambda _path, key, _content_type: f"https://storage.test/{key}",
    )

    assert extracted == [91.25, 92.5, 93.75]
    assert len(captures) == 3
    assert all(90.0 <= timestamp < 95.0 for timestamp in extracted)


def test_materialize_scene_reference_captures_skips_failed_frame():
    config = SimpleNamespace(
        generation_reference_captures_enabled=True,
        generation_reference_capture_max_per_scene=3,
    )

    def extractor(_source: str, timestamp_sec: float, output_path: Path) -> None:
        if timestamp_sec == 7.5:
            raise RuntimeError("boom")
        output_path.write_bytes(b"webp")

    captures = materialize_scene_reference_captures(
        source="source.mp4",
        project_id="project-1",
        generation_request_id="generation-1",
        scene={"start_time_sec": 3, "end_time_sec": 12},
        scene_number=2,
        config=config,
        extractor=extractor,
        uploader=lambda _path, key, _content_type: f"https://storage.test/{key}",
    )

    assert [capture["label"] for capture in captures] == ["00:05", "00:10"]


def test_attach_reference_captures_to_generation_result_merges_scene_field():
    config = SimpleNamespace(
        generation_reference_captures_enabled=True,
        generation_reference_capture_max_per_scene=3,
    )
    result = {
        "guideContent": {
            "filming_guide": {
                "scenes": [
                    {"scene_no": 1, "start_time_sec": 0, "end_time_sec": 3, "visual": "hook"},
                ],
            },
        },
    }
    context = {
        "projectId": "project-1",
        "generationRequestId": "generation-1",
        "analysisRawPayload": {"source_asset": {"public_url": "https://source.test/video.webm"}},
    }

    updated = attach_reference_captures_to_generation_result(
        result,
        context=context,
        config=config,
        extractor=lambda _source, _timestamp, output_path: output_path.write_bytes(b"webp"),
        uploader=lambda _path, key, _content_type: f"https://storage.test/{key}",
    )

    captures = updated["guideContent"]["filming_guide"]["scenes"][0]["reference_captures"]
    assert len(captures) == 2
    assert captures[0]["image_path"].endswith("scene-001-01.webp")
    assert captures[0]["image_url"].endswith("scene-001-01.webp")


def test_attach_reference_captures_disabled_leaves_result_unchanged():
    config = SimpleNamespace(
        generation_reference_captures_enabled=False,
        generation_reference_capture_max_per_scene=3,
    )
    result = {"guideContent": {"filming_guide": {"scenes": []}}}

    assert attach_reference_captures_to_generation_result(result, context={}, config=config) is result


def test_resolve_reference_capture_source_from_nested_payload():
    assert resolve_reference_capture_source({
        "analysisRawPayload": {
            "source_asset": {
                "source_video": {
                    "public_url": "https://source.test/video.webm",
                },
            },
        },
    }) == "https://source.test/video.webm"


def test_resolve_scene_time_window_supports_generation_time_range():
    assert resolve_scene_time_window({"time_range": "12.0s − 22.0s"}) == (12.0, 22.0)
    assert resolve_scene_time_window({"timeRange": "00:12 - 00:22"}) == (12.0, 22.0)
    assert resolve_scene_time_window({"duration_sec": 2}) == (0.0, 2.0)
