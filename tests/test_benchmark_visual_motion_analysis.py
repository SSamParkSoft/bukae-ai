from pathlib import Path

from src.platform.benchmark.visual_motion_analysis import (
    build_visual_motion_analysis,
    compact_visual_motion_beats,
)


def test_build_visual_motion_analysis_returns_compact_unavailable_result_without_source_video():
    result = build_visual_motion_analysis(
        local_video_path=Path('/tmp/bukae-missing-source-video.webm'),
        scenes=[
            {
                'scene_number': 1,
                'start_time_sec': 0.0,
                'end_time_sec': 4.0,
            }
        ],
        duration_sec=10.0,
    )

    assert result['status'] == 'source_video_unavailable'
    assert result['sampled_frame_count'] == 0
    assert result['scenes'][0]['scene_number'] == 1
    assert result['scenes'][0]['hand_activity'] == '손동작 관찰 제한'


def test_compact_visual_motion_beats_keeps_only_prompt_safe_scene_signals():
    beats = compact_visual_motion_beats(
        {
            'scenes': [
                {
                    'scene_number': 2,
                    'start_time_sec': 3.0,
                    'end_time_sec': 7.5,
                    'composition': '중앙 배치 상반신 바스트샷',
                    'face_direction': '정면에 가까움',
                    'body_pose': '팔을 교차하거나 팔짱에 가까움',
                    'hand_activity': '손 노출과 제스처가 뚜렷함',
                    'expression_hint': '말하거나 반응하는 입모양',
                    'motion_level': '움직임 보통',
                    'raw_landmarks': [1, 2, 3],
                }
            ]
        }
    )

    assert beats == [
        {
            'scene_number': 2,
            'time_range': '3.0-7.5',
            'composition': '중앙 배치 상반신 바스트샷',
            'face_direction': '정면에 가까움',
            'body_pose': '팔을 교차하거나 팔짱에 가까움',
            'hand_activity': '손 노출과 제스처가 뚜렷함',
            'expression_hint': '말하거나 반응하는 입모양',
            'motion_level': '움직임 보통',
        }
    ]
