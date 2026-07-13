import os
import tempfile
import unittest

from src.utils.artifact_manifest import build_generation_artifact_manifest
from src.utils.artifact_validation import (
    ArtifactValidationError,
    TRUSTED_REFERENCE_TIMELINE_FLAG,
    build_generation_strategy_context,
    build_generation_validation_context,
    validate_final_artifacts,
    validate_generated_outputs,
)
from src.utils.storage_paths import (
    build_artifact_manifest_storage_key,
    build_artifact_storage_key,
    build_source_video_storage_key,
)


class ArtifactValidationTest(unittest.TestCase):
    @staticmethod
    def _long_reference_guide(*, forged_meta: bool = False):
        meta = {"target_duration_sec": 80}
        if forged_meta:
            meta[TRUSTED_REFERENCE_TIMELINE_FLAG] = True
        return {
            "meta": meta,
            "production_specs": {
                "target_cps": 5.0,
                "target_silence_ratio": 0.2,
                "recommended_cut_count": 16,
            },
            "camera_guide": {"face_instruction": "원본 장면 구성 유지"},
            "differentiation": {},
            "scenes": [
                {
                    "scene_number": index,
                    "duration_sec": 5.0,
                    "subject": f"원본 장면 {index}",
                    "camera_action": "원본 카메라 동작 유지",
                    "director_note": "원본 씬 경계 유지",
                }
                for index in range(1, 17)
            ],
        }

    @staticmethod
    def _long_reference_script():
        return "| 타임라인 |\n| :--- |\n" + "\n".join(
            f"| scene {index} |" for index in range(1, 17)
        )

    def test_validate_generated_outputs_accepts_long_trusted_reference_timeline(self):
        validation_context = build_generation_validation_context(
            total_cuts=16,
            cps=5.0,
            silence_ratio=0.2,
            face_appears_in_video=False,
        )
        validation_context[TRUSTED_REFERENCE_TIMELINE_FLAG] = True

        validate_generated_outputs(
            self._long_reference_guide(),
            self._long_reference_script(),
            validation_context,
        )

    def test_validate_generated_outputs_rejects_long_generic_timeline(self):
        with self.assertRaisesRegex(ArtifactValidationError, "between 15 and 60"):
            validate_generated_outputs(
                self._long_reference_guide(),
                self._long_reference_script(),
            )

    def test_validate_generated_outputs_does_not_trust_forged_output_meta(self):
        with self.assertRaisesRegex(ArtifactValidationError, "between 15 and 60"):
            validate_generated_outputs(
                self._long_reference_guide(forged_meta=True),
                self._long_reference_script(),
            )

    def test_validate_generated_outputs_accepts_non_empty_values(self):
        validate_generated_outputs(
            {
                "meta": {"target_duration_sec": 30},
                "production_specs": {
                    "target_cps": 5.0,
                    "target_silence_ratio": 0.2,
                    "recommended_cut_count": 3,
                },
                "camera_guide": {"face_instruction": "절대 얼굴 등장 금지"},
                "differentiation": {"cta": "지금 링크 클릭", "core_message": "핵심 메시지"},
                "scenes": [
                    {
                        "scene_number": 1,
                        "scene_role": "hook",
                        "duration_sec": 7.5,
                        "subject": "제품",
                        "camera_action": "고정",
                        "director_note": "핵심 장점 강조",
                        "role_purpose": "초반 이탈 방지",
                        "planning_rationale": "제품 변화를 먼저 보여준다.",
                        "reference_mapping": "레퍼런스의 후킹 구조를 제품 변화로 변환",
                    },
                    {
                        "scene_number": 2,
                        "scene_role": "problem",
                        "duration_sec": 7.5,
                        "subject": "불편 상황",
                        "camera_action": "줌인",
                        "director_note": "문제 강조",
                        "role_purpose": "문제 제기",
                        "planning_rationale": "타겟 불편을 보여준다.",
                        "reference_mapping": "레퍼런스의 상황 제시 구조를 문제 제기로 변환",
                    },
                    {
                        "scene_number": 3,
                        "scene_role": "proof",
                        "duration_sec": 7.5,
                        "subject": "손",
                        "camera_action": "줌인",
                        "director_note": "사용 장면 강조",
                        "role_purpose": "근거 제시",
                        "planning_rationale": "사용 장면으로 신뢰를 만든다.",
                        "reference_mapping": "레퍼런스의 근거 구조를 제품 데모로 변환",
                    },
                    {
                        "scene_number": 4,
                        "scene_role": "cta",
                        "duration_sec": 7.5,
                        "subject": "텍스트",
                        "camera_action": "슬라이드",
                        "director_note": "CTA 강조",
                        "role_purpose": "행동 유도",
                        "planning_rationale": "마지막 행동을 한 가지로 좁힌다.",
                        "reference_mapping": "레퍼런스의 마무리 구조를 상품 CTA로 변환",
                    },
                ],
            },
            "| 타임라인 |\n| :--- |\n| 00:00~00:10 | 제품 클로즈업 | 첫 줄 | 지시 1 |\n| 00:10~00:20 | 손 사용 장면 | 둘째 줄 | 지시 2 |\n| 00:20~00:30 | CTA 자막 | 셋째 줄 | 지시 3 |",
            build_generation_validation_context(
                total_cuts=3,
                cps=5.0,
                silence_ratio=0.2,
                face_appears_in_video=False,
                video_type="상품홍보",
            ),
        )

    def test_validate_generated_outputs_enforces_structure_transfer_mapping_order(self):
        filming_guide = {
            "meta": {"target_duration_sec": 30},
            "production_specs": {
                "target_cps": 5.0,
                "target_silence_ratio": 0.2,
                "recommended_cut_count": 3,
            },
            "camera_guide": {"face_instruction": "제품 중심"},
            "differentiation": {"cta": "지금 확인하기", "core_message": "핵심 메시지"},
            "scenes": [
                {
                    "scene_number": 1,
                    "scene_role": "hook",
                    "duration_sec": 8,
                    "subject": "첫 장면",
                    "camera_action": "고정",
                    "director_note": "결과 먼저",
                    "role_purpose": "후킹",
                    "planning_rationale": "레퍼런스 첫 장면 기능 유지",
                    "reference_mapping": "reference scene 1을 제품 결과 장면으로 변환",
                    "narration": "바로 달라집니다.",
                },
                {
                    "scene_number": 2,
                    "scene_role": "silent_gap",
                    "duration_sec": 4,
                    "subject": "무음 전환",
                    "camera_action": "하드컷",
                    "director_note": "말 없이 제품만 보여준다",
                    "role_purpose": "호흡 유지",
                    "planning_rationale": "레퍼런스 무음 구간 유지",
                    "reference_mapping": "reference silent gap 1->2 preserved",
                    "narration": "",
                },
                {
                    "scene_number": 3,
                    "scene_role": "cta",
                    "duration_sec": 8,
                    "subject": "마지막 CTA",
                    "camera_action": "자막",
                    "director_note": "행동 유도",
                    "role_purpose": "전환",
                    "planning_rationale": "레퍼런스 두 번째 장면 기능 유지",
                    "reference_mapping": "reference scene 2를 CTA로 변환",
                    "narration": "지금 확인해 보세요.",
                },
            ],
        }

        validate_generated_outputs(
            filming_guide,
            "| 타임라인 |\n| :--- |\n| 1 |\n| 2 |\n| 3 |",
            build_generation_validation_context(
                total_cuts=3,
                cps=5.0,
                silence_ratio=0.2,
                face_appears_in_video=False,
                video_type="상품홍보",
                reference_transfer={
                    "reference_usage_mode": "structure_transfer",
                    "reference_scene_count": 2,
                    "reference_timeline": [{"scene_number": 1}, {"scene_number": 2}],
                    "silent_gap_beats": [
                        {
                            "beat_id": "silent_gap_after_scene_1",
                            "from_scene_number": 1,
                            "to_scene_number": 2,
                        }
                    ],
                    "silent_gap_strategy": "무음 유지",
                },
            ),
        )

        filming_guide["scenes"][1]["narration"] = "여기서 잠깐 보세요."
        with self.assertRaisesRegex(ArtifactValidationError, "silent gap scenes must keep narration empty"):
            validate_generated_outputs(
                filming_guide,
                "| 타임라인 |\n| :--- |\n| 1 |\n| 2 |\n| 3 |",
                build_generation_validation_context(
                    total_cuts=3,
                    cps=5.0,
                    silence_ratio=0.2,
                    face_appears_in_video=False,
                    video_type="상품홍보",
                    reference_transfer={
                        "reference_usage_mode": "structure_transfer",
                        "reference_scene_count": 2,
                        "reference_timeline": [{"scene_number": 1}, {"scene_number": 2}],
                        "silent_gap_beats": [
                            {
                                "beat_id": "silent_gap_after_scene_1",
                                "from_scene_number": 1,
                                "to_scene_number": 2,
                            }
                        ],
                        "silent_gap_strategy": "무음 유지",
                    },
                ),
            )

    def test_validate_generated_outputs_rejects_missing_structure_transfer_scene(self):
        with self.assertRaisesRegex(ArtifactValidationError, "exactly match reference scenes plus silent gaps"):
            validate_generated_outputs(
                {
                    "meta": {"target_duration_sec": 30},
                    "production_specs": {
                        "target_cps": 5.0,
                        "target_silence_ratio": 0.2,
                        "recommended_cut_count": 2,
                    },
                    "camera_guide": {"face_instruction": "제품 중심"},
                    "differentiation": {"cta": "지금 확인하기", "core_message": "핵심 메시지"},
                    "scenes": [
                        {
                            "scene_number": 1,
                            "scene_role": "hook",
                            "duration_sec": 10,
                            "subject": "첫 장면",
                            "camera_action": "고정",
                            "director_note": "후킹",
                            "role_purpose": "후킹",
                            "planning_rationale": "레퍼런스 첫 장면",
                            "reference_mapping": "reference scene 1",
                        },
                        {
                            "scene_number": 2,
                            "scene_role": "cta",
                            "duration_sec": 10,
                            "subject": "마지막",
                            "camera_action": "자막",
                            "director_note": "CTA",
                            "role_purpose": "전환",
                            "planning_rationale": "레퍼런스 두 번째 장면",
                            "reference_mapping": "reference scene 2",
                        },
                    ],
                },
                "| 타임라인 |\n| :--- |\n| 1 |\n| 2 |",
                build_generation_validation_context(
                    total_cuts=2,
                    cps=5.0,
                    silence_ratio=0.2,
                    face_appears_in_video=False,
                    video_type="상품홍보",
                    reference_transfer={
                        "reference_usage_mode": "structure_transfer",
                        "reference_scene_count": 2,
                        "reference_timeline": [{"scene_number": 1}, {"scene_number": 2}],
                        "silent_gap_beats": [
                            {
                                "beat_id": "silent_gap_after_scene_1",
                                "from_scene_number": 1,
                                "to_scene_number": 2,
                            }
                        ],
                    },
                ),
            )

    def test_validate_generated_outputs_accepts_product_promo_four_scene_contract_against_many_benchmark_cuts(self):
        validate_generated_outputs(
            {
                "meta": {"target_duration_sec": 30},
                "production_specs": {
                    "target_cps": 5.0,
                    "target_silence_ratio": 0.2,
                    "recommended_cut_count": 4,
                },
                "camera_guide": {"face_instruction": "절대 얼굴 등장 금지"},
                "differentiation": {"cta": "저장하고 공유하기", "core_message": "새로운 레시피"},
                "scenes": [
                    {
                        "scene_number": 1,
                        "scene_role": "hook",
                        "duration_sec": 7.5,
                        "subject": "완성 비주얼",
                        "camera_action": "클로즈업",
                        "director_note": "완성샷으로 시선 고정",
                        "role_purpose": "초반 이탈 방지",
                        "planning_rationale": "레퍼런스의 결과 선공개 구조를 완성 비주얼로 변환",
                        "reference_mapping": "hook 구조 변환",
                    },
                    {
                        "scene_number": 2,
                        "scene_role": "problem",
                        "duration_sec": 7.5,
                        "subject": "지겨운 기존 조합",
                        "camera_action": "정면 고정",
                        "director_note": "문제 공감",
                        "role_purpose": "상황과 문제 제기",
                        "planning_rationale": "사용자의 지겨움 문제를 씬으로 구체화",
                        "reference_mapping": "context/problem 구조 변환",
                    },
                    {
                        "scene_number": 3,
                        "scene_role": "proof",
                        "duration_sec": 7.5,
                        "subject": "조리 과정",
                        "camera_action": "탑샷",
                        "director_note": "재료 조합 증명",
                        "role_purpose": "근거와 데모",
                        "planning_rationale": "사용자 입력 재료를 실제 장면으로 증명",
                        "reference_mapping": "proof/story 구조 변환",
                    },
                    {
                        "scene_number": 4,
                        "scene_role": "cta",
                        "duration_sec": 7.5,
                        "subject": "저장 CTA",
                        "camera_action": "자막 중심",
                        "director_note": "저장 행동 유도",
                        "role_purpose": "행동 유도",
                        "planning_rationale": "사용자의 저장/공유 CTA를 마무리로 반영",
                        "reference_mapping": "cta/closing 구조 변환",
                    },
                ],
            },
            "| 타임라인 |\n| :--- |\n| 1 |\n| 2 |\n| 3 |\n| 4 |",
            build_generation_validation_context(
                total_cuts=32,
                cps=5.0,
                silence_ratio=0.2,
                face_appears_in_video=False,
                video_type="상품홍보",
            ),
        )

    def test_validate_generated_outputs_accepts_product_promotion_code_for_four_scene_contract(self):
        validate_generated_outputs(
            {
                "meta": {"target_duration_sec": 30},
                "production_specs": {
                    "target_cps": 5.0,
                    "target_silence_ratio": 0.2,
                    "recommended_cut_count": 4,
                },
                "camera_guide": {"face_instruction": "절대 얼굴 등장 금지"},
                "differentiation": {"cta": "저장하고 공유하기", "core_message": "새로운 레시피"},
                "scenes": [
                    {
                        "scene_number": 1,
                        "scene_role": "hook",
                        "duration_sec": 7.5,
                        "subject": "완성 비주얼",
                        "camera_action": "클로즈업",
                        "director_note": "완성샷으로 시선 고정",
                        "role_purpose": "초반 이탈 방지",
                        "planning_rationale": "레퍼런스의 결과 선공개 구조를 완성 비주얼로 변환",
                        "reference_mapping": "hook 구조 변환",
                    },
                    {
                        "scene_number": 2,
                        "scene_role": "problem",
                        "duration_sec": 7.5,
                        "subject": "지겨운 기존 조합",
                        "camera_action": "정면 고정",
                        "director_note": "문제 공감",
                        "role_purpose": "상황과 문제 제기",
                        "planning_rationale": "사용자의 지겨움 문제를 씬으로 구체화",
                        "reference_mapping": "context/problem 구조 변환",
                    },
                    {
                        "scene_number": 3,
                        "scene_role": "proof",
                        "duration_sec": 7.5,
                        "subject": "조리 과정",
                        "camera_action": "탑샷",
                        "director_note": "재료 조합 증명",
                        "role_purpose": "근거와 데모",
                        "planning_rationale": "사용자 입력 재료를 실제 장면으로 증명",
                        "reference_mapping": "proof/story 구조 변환",
                    },
                    {
                        "scene_number": 4,
                        "scene_role": "cta",
                        "duration_sec": 7.5,
                        "subject": "저장 CTA",
                        "camera_action": "자막 중심",
                        "director_note": "저장 행동 유도",
                        "role_purpose": "행동 유도",
                        "planning_rationale": "사용자의 저장/공유 CTA를 마무리로 반영",
                        "reference_mapping": "cta/closing 구조 변환",
                    },
                ],
            },
            "| 타임라인 |\n| :--- |\n| 1 |\n| 2 |\n| 3 |\n| 4 |",
            build_generation_validation_context(
                total_cuts=13,
                cps=5.0,
                silence_ratio=0.2,
                face_appears_in_video=False,
                video_type="PRODUCT_PROMOTION",
            ),
        )

    def test_validate_generated_outputs_accepts_llm_selected_product_promo_scene_roles(self):
        validate_generated_outputs(
            {
                "meta": {"target_duration_sec": 30},
                "production_specs": {
                    "target_cps": 5.0,
                    "target_silence_ratio": 0.2,
                    "recommended_cut_count": 4,
                },
                "camera_guide": {"face_instruction": "절대 얼굴 등장 금지"},
                "differentiation": {"cta": "지금 링크 클릭", "core_message": "핵심 메시지"},
                "scenes": [
                    {
                        "scene_number": 1,
                        "scene_role": "결과 선공개",
                        "duration_sec": 3.5,
                        "subject": "완성 비주얼",
                        "camera_action": "고정",
                        "director_note": "후킹",
                        "role_purpose": "초반 이탈 방지",
                        "planning_rationale": "변화를 먼저 보여준다.",
                        "reference_mapping": "후킹 구조 변환",
                    },
                    {
                        "scene_number": 2,
                        "scene_role": "간편함 증명",
                        "duration_sec": 6.5,
                        "subject": "재료 투입",
                        "camera_action": "줌인",
                        "director_note": "간편함",
                        "role_purpose": "과정 압축",
                        "planning_rationale": "불편을 행동 차이로 보여준다.",
                        "reference_mapping": "데모 구조 변환",
                    },
                    {
                        "scene_number": 3,
                        "scene_role": "맛 증명",
                        "duration_sec": 14.0,
                        "subject": "시식 반응",
                        "camera_action": "줌인",
                        "director_note": "반응",
                        "role_purpose": "근거 제시",
                        "planning_rationale": "근거를 보여준다.",
                        "reference_mapping": "증명 구조 변환",
                    },
                    {
                        "scene_number": 4,
                        "scene_role": "저장 유도",
                        "duration_sec": 6.0,
                        "subject": "저장 CTA",
                        "camera_action": "고정",
                        "director_note": "저장",
                        "role_purpose": "행동 유도",
                        "planning_rationale": "행동을 유도한다.",
                        "reference_mapping": "마무리 구조 변환",
                    },
                ],
            },
            "| 타임라인 |\n| :--- |\n| 1 |\n| 2 |\n| 3 |\n| 4 |",
            build_generation_validation_context(
                total_cuts=4,
                cps=5.0,
                silence_ratio=0.2,
                face_appears_in_video=False,
                video_type="상품홍보",
            ),
        )

    def test_validate_generated_outputs_rejects_missing_product_promo_scene_rationale(self):
        with self.assertRaises(ArtifactValidationError):
            validate_generated_outputs(
                {
                    "meta": {"target_duration_sec": 30},
                    "production_specs": {
                        "target_cps": 5.0,
                        "target_silence_ratio": 0.2,
                        "recommended_cut_count": 4,
                    },
                    "camera_guide": {"face_instruction": "절대 얼굴 등장 금지"},
                    "differentiation": {"cta": "지금 링크 클릭", "core_message": "핵심 메시지"},
                    "scenes": [
                        {
                            "scene_number": 1,
                            "scene_role": "hook",
                            "duration_sec": 7.5,
                            "subject": "제품",
                            "camera_action": "고정",
                            "director_note": "후킹",
                            "role_purpose": "초반 이탈 방지",
                            "planning_rationale": "",
                            "reference_mapping": "후킹 구조 변환",
                        },
                        {
                            "scene_number": 2,
                            "scene_role": "problem",
                            "duration_sec": 7.5,
                            "subject": "문제",
                            "camera_action": "줌인",
                            "director_note": "문제",
                            "role_purpose": "문제 제기",
                            "planning_rationale": "불편을 보여준다.",
                            "reference_mapping": "문제 구조 변환",
                        },
                        {
                            "scene_number": 3,
                            "scene_role": "proof",
                            "duration_sec": 7.5,
                            "subject": "근거",
                            "camera_action": "줌인",
                            "director_note": "근거",
                            "role_purpose": "근거 제시",
                            "planning_rationale": "근거를 보여준다.",
                            "reference_mapping": "증명 구조 변환",
                        },
                        {
                            "scene_number": 4,
                            "scene_role": "cta",
                            "duration_sec": 7.5,
                            "subject": "CTA",
                            "camera_action": "고정",
                            "director_note": "CTA",
                            "role_purpose": "행동 유도",
                            "planning_rationale": "행동을 유도한다.",
                            "reference_mapping": "CTA 구조 변환",
                        },
                    ],
                },
                "| 타임라인 |\n| :--- |\n| 1 |\n| 2 |\n| 3 |\n| 4 |",
                build_generation_validation_context(
                    total_cuts=4,
                    cps=5.0,
                    silence_ratio=0.2,
                    face_appears_in_video=False,
                    video_type="상품홍보",
                ),
            )

    def test_validate_generated_outputs_accepts_reference_driven_product_promo_order(self):
        validate_generated_outputs(
            {
                "meta": {"target_duration_sec": 30},
                "production_specs": {
                    "target_cps": 5.0,
                    "target_silence_ratio": 0.2,
                    "recommended_cut_count": 4,
                },
                "camera_guide": {"face_instruction": "절대 얼굴 등장 금지"},
                "differentiation": {"cta": "저장하고 공유하기", "core_message": "새로운 레시피"},
                "scenes": [
                    {
                        "scene_number": 1,
                        "scene_role": "hook",
                        "duration_sec": 7.5,
                        "subject": "완성 비주얼",
                        "camera_action": "클로즈업",
                        "director_note": "후킹",
                        "role_purpose": "초반 이탈 방지",
                        "planning_rationale": "레퍼런스 후킹 변환",
                        "reference_mapping": "hook 구조 변환",
                    },
                    {
                        "scene_number": 2,
                        "scene_role": "proof",
                        "duration_sec": 7.5,
                        "subject": "조리 과정",
                        "camera_action": "탑샷",
                        "director_note": "근거",
                        "role_purpose": "근거와 데모",
                        "planning_rationale": "사용자 재료 증명",
                        "reference_mapping": "proof 구조 변환",
                    },
                    {
                        "scene_number": 3,
                        "scene_role": "problem",
                        "duration_sec": 7.5,
                        "subject": "지겨운 기존 조합",
                        "camera_action": "정면 고정",
                        "director_note": "문제",
                        "role_purpose": "상황과 문제 제기",
                        "planning_rationale": "사용자 문제 반영",
                        "reference_mapping": "problem 구조 변환",
                    },
                    {
                        "scene_number": 4,
                        "scene_role": "cta",
                        "duration_sec": 7.5,
                        "subject": "저장 CTA",
                        "camera_action": "자막 중심",
                        "director_note": "CTA",
                        "role_purpose": "행동 유도",
                        "planning_rationale": "사용자 CTA 반영",
                        "reference_mapping": "cta 구조 변환",
                    },
                ],
            },
            "| 타임라인 |\n| :--- |\n| 1 |\n| 2 |\n| 3 |\n| 4 |",
            build_generation_validation_context(
                total_cuts=32,
                cps=5.0,
                silence_ratio=0.2,
                face_appears_in_video=False,
                video_type="상품홍보",
            ),
        )

    def test_validate_generated_outputs_rejects_duplicate_product_promo_scene_subjects(self):
        with self.assertRaises(ArtifactValidationError):
            validate_generated_outputs(
                {
                    "meta": {"target_duration_sec": 30},
                    "production_specs": {
                        "target_cps": 5.0,
                        "target_silence_ratio": 0.2,
                        "recommended_cut_count": 4,
                    },
                    "camera_guide": {"face_instruction": "절대 얼굴 등장 금지"},
                    "differentiation": {"cta": "저장하고 공유하기", "core_message": "새로운 레시피"},
                    "scenes": [
                        {
                            "scene_number": 1,
                            "scene_role": "hook",
                            "duration_sec": 7.5,
                            "subject": "완성 비주얼",
                            "camera_action": "클로즈업",
                            "director_note": "후킹",
                            "role_purpose": "초반 이탈 방지",
                            "planning_rationale": "레퍼런스 후킹 변환",
                            "reference_mapping": "hook 구조 변환",
                        },
                        {
                            "scene_number": 2,
                            "scene_role": "problem",
                            "duration_sec": 7.5,
                            "subject": "중복 장면",
                            "camera_action": "정면 고정",
                            "director_note": "문제",
                            "role_purpose": "상황과 문제 제기",
                            "planning_rationale": "사용자 문제 반영",
                            "reference_mapping": "problem 구조 변환",
                        },
                        {
                            "scene_number": 3,
                            "scene_role": "proof",
                            "duration_sec": 7.5,
                            "subject": "중복 장면",
                            "camera_action": "탑샷",
                            "director_note": "근거",
                            "role_purpose": "근거와 데모",
                            "planning_rationale": "사용자 재료 증명",
                            "reference_mapping": "proof 구조 변환",
                        },
                        {
                            "scene_number": 4,
                            "scene_role": "cta",
                            "duration_sec": 7.5,
                            "subject": "저장 CTA",
                            "camera_action": "자막 중심",
                            "director_note": "CTA",
                            "role_purpose": "행동 유도",
                            "planning_rationale": "사용자 CTA 반영",
                            "reference_mapping": "cta 구조 변환",
                        },
                    ],
                },
                "| 타임라인 |\n| :--- |\n| 1 |\n| 2 |\n| 3 |\n| 4 |",
                build_generation_validation_context(
                    total_cuts=32,
                    cps=5.0,
                    silence_ratio=0.2,
                    face_appears_in_video=False,
                    video_type="상품홍보",
                ),
            )

    def test_validate_generated_outputs_rejects_empty_guide(self):
        with self.assertRaises(ArtifactValidationError):
            validate_generated_outputs({}, "# script")

    def test_validate_generated_outputs_rejects_blank_script(self):
        with self.assertRaises(ArtifactValidationError):
            validate_generated_outputs({"scenes": [{"id": 1}]}, "   ")

    def test_validate_generated_outputs_rejects_face_subject_when_face_free(self):
        with self.assertRaises(ArtifactValidationError):
            validate_generated_outputs(
                {
                    "meta": {"target_duration_sec": 30},
                    "production_specs": {
                        "target_cps": 5.0,
                        "target_silence_ratio": 0.2,
                    "recommended_cut_count": 1,
                },
                "camera_guide": {"face_instruction": "얼굴 위주로 잡아주세요"},
                "differentiation": {"cta": "지금 구매", "core_message": "핵심"},
                "scenes": [{"scene_number": 1, "duration_sec": 30, "subject": "얼굴 클로즈업", "camera_action": "고정", "director_note": "표정 강조"}],
            },
            "| 타임라인 |\n| :--- |\n| row |",
            build_generation_validation_context(
                total_cuts=1,
                    cps=5.0,
                    silence_ratio=0.2,
                    face_appears_in_video=False,
                    video_type="상품홍보",
                ),
            )

    def test_validate_generated_outputs_allows_face_subject_when_user_face_plan_allows_it(self):
        validate_generated_outputs(
            {
                "meta": {"target_duration_sec": 30},
                "production_specs": {
                    "target_cps": 5.0,
                    "target_silence_ratio": 0.2,
                    "recommended_cut_count": 2,
                },
                "camera_guide": {"face_instruction": "사용자 얼굴 리액션 컷을 초반과 마무리에 배치"},
                "differentiation": {"cta": "지금 구매", "core_message": "핵심"},
                "scenes": [
                    {
                        "scene_number": 1,
                        "duration_sec": 15,
                        "subject": "얼굴 리액션과 제품 클로즈업",
                        "camera_action": "고정",
                        "director_note": "표정 강조",
                        "role_purpose": "후킹",
                        "planning_rationale": "사용자 얼굴 출연 설정 반영",
                        "reference_mapping": "리액션 구조 전이",
                    },
                    {
                        "scene_number": 2,
                        "duration_sec": 15,
                        "subject": "상세페이지 CTA",
                        "camera_action": "고정",
                        "director_note": "CTA 강조",
                        "role_purpose": "행동 유도",
                        "planning_rationale": "사용자 CTA 반영",
                        "reference_mapping": "마무리 구조 전이",
                    },
                ],
            },
            "| 타임라인 |\n| :--- |\n| row |\n| row |",
            build_generation_validation_context(
                total_cuts=2,
                cps=5.0,
                silence_ratio=0.2,
                face_appears_in_video=False,
                video_type="상품홍보",
                face_exposure_plan="얼굴 포함 직접 출연",
            ),
        )

    def test_validate_generated_outputs_rejects_missing_cta_for_product_promo(self):
        with self.assertRaises(ArtifactValidationError):
            validate_generated_outputs(
                {
                    "meta": {"target_duration_sec": 30},
                    "production_specs": {
                        "target_cps": 5.0,
                        "target_silence_ratio": 0.2,
                    "recommended_cut_count": 1,
                },
                "camera_guide": {"face_instruction": "절대 얼굴 등장 금지"},
                "differentiation": {"cta": "", "core_message": "좋아요"},
                "scenes": [{"scene_number": 1, "duration_sec": 30, "subject": "제품 클로즈업", "camera_action": "고정", "director_note": "제품 강조"}],
            },
            "| 타임라인 |\n| :--- |\n| row |",
            build_generation_validation_context(
                total_cuts=1,
                    cps=5.0,
                    silence_ratio=0.2,
                    face_appears_in_video=False,
                    video_type="상품홍보",
                ),
            )

    def test_validate_generated_outputs_rejects_duration_sum_over_max(self):
        with self.assertRaises(ArtifactValidationError):
            validate_generated_outputs(
                {
                    "meta": {"target_duration_sec": 30},
                    "production_specs": {
                        "target_cps": 5.0,
                        "target_silence_ratio": 0.2,
                        "recommended_cut_count": 2,
                    },
                    "camera_guide": {"face_instruction": "절대 얼굴 등장 금지"},
                    "differentiation": {"cta": "지금 구매", "core_message": "핵심"},
                    "scenes": [
                        {"scene_number": 1, "duration_sec": 16, "subject": "제품", "camera_action": "고정", "director_note": "장점"},
                        {"scene_number": 2, "duration_sec": 16, "subject": "텍스트", "camera_action": "고정", "director_note": "CTA"},
                    ],
                },
                "| 타임라인 |\n| :--- |\n| row |",
                build_generation_validation_context(
                    total_cuts=2,
                    cps=5.0,
                    silence_ratio=0.2,
                    face_appears_in_video=False,
                    video_type="상품홍보",
                ),
            )

    def test_validate_generated_outputs_rejects_too_few_script_rows(self):
        with self.assertRaises(ArtifactValidationError):
            validate_generated_outputs(
                {
                    "meta": {"target_duration_sec": 30},
                    "production_specs": {
                        "target_cps": 5.0,
                        "target_silence_ratio": 0.2,
                        "recommended_cut_count": 3,
                    },
                    "camera_guide": {"face_instruction": "절대 얼굴 등장 금지"},
                    "differentiation": {"cta": "지금 구매", "core_message": "핵심"},
                    "scenes": [
                        {"scene_number": 1, "duration_sec": 10, "subject": "제품", "camera_action": "고정", "director_note": "장점"},
                        {"scene_number": 2, "duration_sec": 10, "subject": "텍스트", "camera_action": "고정", "director_note": "후킹"},
                        {"scene_number": 3, "duration_sec": 10, "subject": "CTA", "camera_action": "고정", "director_note": "전환"},
                    ],
                },
                "| 타임라인 |\n| :--- |\n| 00:00~00:10 | 장면 | 대사 | 지시 |\n",
                build_generation_validation_context(
                    total_cuts=3,
                    cps=5.0,
                    silence_ratio=0.2,
                    face_appears_in_video=False,
                    video_type="상품홍보",
                ),
            )

    def test_build_generation_strategy_context_includes_profile_and_slots(self):
        context = build_generation_strategy_context(
            video_type="정보전달",
            benchmark_profile={"benchmark_cluster": "교육::balanced", "profile_summary": "정보 전달형"},
            analysis_evidence_summary={"headline": "근거 요약"},
            filled_slots={
                "target_audience": "직장인",
                "core_message": "이 팁 꼭 알아야 해요",
                "style_preference": "속도감 있게",
            },
        )

        self.assertEqual(context["video_type"], "정보전달")
        self.assertEqual(context["benchmark_cluster"], "교육::balanced")
        self.assertIn("core_message", context["filled_slot_keys"])
        self.assertEqual(context["target_audience_hint"], "직장인")
        self.assertEqual(context["style_preference_hint"], "속도감 있게")

    def test_validate_final_artifacts_accepts_existing_files_and_http_urls(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            guide_path = os.path.join(temp_dir, "guide.json")
            script_path = os.path.join(temp_dir, "script.md")
            manifest_path = os.path.join(temp_dir, "artifact_manifest.json")

            with open(guide_path, "w", encoding="utf-8") as guide_file:
                guide_file.write("{\"scenes\":[]}")

            with open(script_path, "w", encoding="utf-8") as script_file:
                script_file.write("# hello")

            with open(manifest_path, "w", encoding="utf-8") as manifest_file:
                manifest_file.write("{\"artifact_group\":\"generation\"}")

            validate_final_artifacts(
                guide_path,
                "https://cdn.example.com/guide.json",
                script_path,
                "https://cdn.example.com/script.md",
                manifest_path,
                "https://cdn.example.com/artifact_manifest.json",
            )

    def test_validate_final_artifacts_rejects_empty_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            guide_path = os.path.join(temp_dir, "guide.json")
            script_path = os.path.join(temp_dir, "script.md")

            with open(guide_path, "w", encoding="utf-8") as guide_file:
                guide_file.write("")

            with open(script_path, "w", encoding="utf-8") as script_file:
                script_file.write("# hello")

            with self.assertRaises(ArtifactValidationError):
                validate_final_artifacts(
                    guide_path,
                    "https://cdn.example.com/guide.json",
                    script_path,
                    "https://cdn.example.com/script.md",
                )

    def test_validate_final_artifacts_rejects_invalid_url(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            guide_path = os.path.join(temp_dir, "guide.json")
            script_path = os.path.join(temp_dir, "script.md")

            with open(guide_path, "w", encoding="utf-8") as guide_file:
                guide_file.write("{\"scenes\":[]}")

            with open(script_path, "w", encoding="utf-8") as script_file:
                script_file.write("# hello")

            with self.assertRaises(ArtifactValidationError):
                validate_final_artifacts(
                    guide_path,
                    "not-a-url",
                    script_path,
                    "https://cdn.example.com/script.md",
                )

    def test_storage_key_builders_use_expected_paths(self):
        self.assertEqual(
            build_source_video_storage_key("job-123"),
            "sources/job-123/source_video.mp4",
        )
        self.assertEqual(
            build_artifact_storage_key("job-123", "guide.json"),
            "artifacts/job-123/guide.json",
        )
        self.assertEqual(
            build_artifact_manifest_storage_key("job-123"),
            "artifacts/job-123/artifact_manifest.json",
        )

    def test_build_generation_artifact_manifest_includes_content_metadata(self):
        manifest = build_generation_artifact_manifest(
            job_id="job-123",
            guide_content={
                "scenes": [{"scene_number": 1, "subject": "제품"}],
                "evaluation_trace": {
                    "traceVersion": "2026.04.eval.v1",
                    "stage": "generation",
                    "selectedVariantId": "balanced",
                },
            },
            guide_storage_path=build_artifact_storage_key("job-123", "guide.json"),
            guide_url="https://cdn.example.com/guide.json",
            script_markdown="| 타임라인 |\n| :--- |\n| 00:00~00:05 | 소개 |",
            script_storage_path=build_artifact_storage_key("job-123", "script.md"),
            script_url="https://cdn.example.com/script.md",
        )

        self.assertEqual(manifest["artifact_group"], "generation")
        self.assertEqual(manifest["job_id"], "job-123")
        self.assertEqual(manifest["summary"]["artifact_count"], 2)
        self.assertEqual(manifest["artifacts"][0]["artifact_name"], "guide")
        self.assertEqual(manifest["artifacts"][0]["content_type"], "application/json")
        self.assertEqual(manifest["artifacts"][1]["artifact_name"], "script")
        self.assertEqual(manifest["artifacts"][1]["content_type"], "text/markdown")
        self.assertTrue(manifest["artifacts"][0]["content_checksum"])
        self.assertTrue(manifest["artifacts"][1]["content_checksum"])
        self.assertEqual(manifest["artifact_policy"]["publication_mode"], "dual_upload_with_manifest")
        self.assertEqual(manifest["preview_payloads"]["guide"]["scene_count"], 1)
        self.assertTrue(manifest["preview_payloads"]["script"]["headline"])
        self.assertEqual(manifest["evaluation_trace"]["stage"], "generation")
        self.assertEqual(manifest["storage_contract"]["evaluation_trace_root_path"], "evaluation_trace")
        self.assertEqual(manifest["storage_contract"]["evaluation_trace_source_path"], "guide_content.evaluation_trace")
        self.assertEqual(manifest["storage_contract"]["trace_version"], "2026.04.eval.v1")


if __name__ == "__main__":
    unittest.main()
