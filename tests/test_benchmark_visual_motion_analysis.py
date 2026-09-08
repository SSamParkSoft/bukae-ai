from src.platform.benchmark.visual_motion_analysis import (
    compact_visual_motion_beats,
)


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
