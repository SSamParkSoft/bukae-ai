from __future__ import annotations

from typing import Any

from src.platform.planning.pt1_question_context import (
    first_text,
    join_strings,
    normalize_string_list,
    safe_float,
)


class BenchmarkCompactContextBuilder:
    def build(self, context: dict[str, Any]) -> dict[str, Any]:
        profile = dict(context.get("benchmarkProfile") or {})
        dna = dict(context.get("benchmarkDna") or {})
        raw = dict(context.get("analysisRawPayload") or {})
        tabs = dict(raw.get("normalized_analysis_tabs") or {})
        hook = dict(tabs.get("hook") or {})
        structure = dict(tabs.get("structure") or {})
        evidence = dict(raw.get("analysis_evidence_summary") or {})
        deep_dive = dict(raw.get("deep_dive_analysis") or {})
        reference_axis_observations = self._build_reference_axis_observations(
            profile=profile,
            dna=dna,
            raw=raw,
            tabs=tabs,
            evidence=evidence,
            deep_dive=deep_dive,
        )
        observations_by_axis = {
            str(item.get("axis") or ""): str(item.get("insight") or "").strip()
            for item in reference_axis_observations
            if isinstance(item, dict)
        }
        hook_pattern = first_text(
            observations_by_axis.get("hook"),
            profile.get("hook_summary"),
            dna.get("hook_model"),
            hook.get("headline"),
            evidence.get("hook_summary"),
            "초반에 문제나 선택 기준을 빠르게 고정하는 훅",
        )
        story_pattern = first_text(
            observations_by_axis.get("story"),
            profile.get("structure_summary"),
            structure.get("overview"),
            evidence.get("summary_lines"),
            "문제 제기 -> 근거/데모 -> 행동 유도",
        )
        cta_pattern = first_text(
            observations_by_axis.get("cta"),
            profile.get("cta_summary"),
            dna.get("cta_model"),
            evidence.get("cta_summary"),
            deep_dive.get("cta_summary"),
            "마지막에 댓글, 저장, 구매, 문의 같은 다음 행동을 분명히 유도함",
        )
        emotion_pattern = first_text(
            observations_by_axis.get("reaction"),
            profile.get("emotion_summary"),
            dna.get("emotion_model"),
            evidence.get("focus_points"),
            deep_dive.get("trend_overlay"),
            "공감, 신뢰, 구매 욕구, 댓글 반응 중 하나를 선명하게 만들도록 설계됨",
        )
        retention_pattern = first_text(
            profile.get("retention_summary"),
            dna.get("retention_model"),
            deep_dive.get("final_deep_dive"),
            "초반 훅 이후 문제와 근거를 이어 붙여 끝까지 보게 만듦",
        )
        proof_pattern = first_text(
            observations_by_axis.get("proof"),
            profile.get("proof_summary"),
            dna.get("proof_model"),
            evidence.get("proof_summary"),
            "주장만 하지 않고 화면, 사례, 수치, 전후 비교로 신뢰를 만듦",
        )
        message_pattern = first_text(
            observations_by_axis.get("message"),
            proof_pattern,
            "영상이 끝난 뒤 하나의 제품 인식이나 변화 메시지를 남김",
        )
        return {
            "hook_pattern": hook_pattern,
            "story_pattern": story_pattern,
            "cta_pattern": cta_pattern,
            "emotion_pattern": emotion_pattern,
            "retention_pattern": retention_pattern,
            "proof_pattern": proof_pattern,
            "message_pattern": message_pattern,
            "editing_pattern": first_text(
                profile.get("editing_summary"),
                raw.get("edit_pace"),
                "짧은 컷과 핵심 자막을 반복하는 빠른 편집",
            ),
            "viral_reason": first_text(
                profile.get("viral_reason"),
                deep_dive.get("final_deep_dive"),
                "기존 선택을 재해석해 시청자가 저장하거나 비교하게 만듦",
            ),
            "transferable_points": normalize_string_list(
                [
                    dna.get("hook_model"),
                    "문제 지적형 훅",
                    "근거/데모 중심 전개",
                    "명확한 행동 추천",
                ]
            ),
            "avoid_points": [
                "레퍼런스의 문구를 그대로 복제하지 않기",
                "원본 카테고리 고유 표현을 사용자 상품에 억지로 붙이지 않기",
            ],
            "reference_style_keywords": normalize_string_list(
                [
                    profile.get("tone_keyword"),
                    "빠른 자막",
                    "문제 제기",
                    "추천형 결말",
                ]
            ),
            "reference_question_seed": self._build_reference_question_seed(
                hook_pattern=hook_pattern,
                story_pattern=story_pattern,
                cta_pattern=cta_pattern,
                emotion_pattern=emotion_pattern,
                message_pattern=message_pattern,
                proof_pattern=proof_pattern,
            ),
            "reference_axis_observations": reference_axis_observations,
        }

    def _build_reference_axis_observations(
        self,
        *,
        profile: dict[str, Any],
        dna: dict[str, Any],
        raw: dict[str, Any],
        tabs: dict[str, Any],
        evidence: dict[str, Any],
        deep_dive: dict[str, Any],
    ) -> list[dict[str, str]]:
        intrinsic = dict(deep_dive.get("intrinsic_analysis") or {})
        scene_visuals = self._scene_visual_highlights(raw)
        hook_scene = first_text(scene_visuals.get("hook"), scene_visuals.get("first"))
        proof_scene = first_text(scene_visuals.get("demo"), scene_visuals.get("proof"))
        cta_scene = first_text(scene_visuals.get("cta"), scene_visuals.get("last"))
        structure = dict(tabs.get("structure") or {})
        source = dict(tabs.get("source") or {})
        metadata = dict(source.get("metadata") or {})
        metadata_description = metadata.get("description")
        description = self._compact_reference_sentence(metadata_description, limit=160)

        hook = first_text(
            self._compact_reference_sentence(intrinsic.get("hook_breakdown"), limit=180),
            self._compact_reference_sentence(evidence.get("hook_summary"), limit=150),
            hook_scene,
            profile.get("hook_summary"),
            dna.get("hook_model"),
        )
        story = first_text(
            self._compact_reference_sentence(intrinsic.get("plot_breakdown"), limit=180),
            self._compact_reference_sentence(structure.get("overview"), limit=150),
            join_strings(profile.get("persuasion_structure")),
            dna.get("story_arc"),
        )
        message = first_text(
            self._compact_reference_sentence(intrinsic.get("viral_point_breakdown"), limit=180),
            self._compact_reference_sentence(description, limit=150),
            self._compact_reference_sentence(evidence.get("headline"), limit=150),
        )
        reaction = first_text(
            self._compact_reference_sentence(evidence.get("focus_points"), limit=160),
            self._compact_reference_sentence(intrinsic.get("viral_point_breakdown"), limit=170),
            self._compact_reference_sentence(intrinsic.get("target_audience_profile"), limit=160),
            join_strings(intrinsic.get("target_audience_keywords")),
            profile.get("target_audience_guess"),
        )
        proof = first_text(
            proof_scene,
            self._compact_reference_sentence(intrinsic.get("editing_breakdown"), limit=170),
            self._compact_reference_sentence(evidence.get("proof_summary"), limit=150),
            dna.get("proof_style"),
        )
        cta = first_text(
            self._compact_reference_sentence(evidence.get("cta_summary"), limit=150),
            self._compact_reference_sentence(description, limit=150),
            cta_scene,
            dna.get("cta_style"),
        )
        items = [
            ("hook", hook, "초반 정지 훅"),
            ("story", story, "전개 구조"),
            ("message", message, "남길 인식"),
            ("reaction", reaction, "유도 반응"),
            ("proof", proof, "보여줄 증명 장면"),
            ("cta", cta, "마무리 행동"),
        ]
        return [
            {"axis": axis, "label": label, "insight": insight}
            for axis, insight, label in items
            if insight
        ]

    def _scene_visual_highlights(self, raw: dict[str, Any]) -> dict[str, str]:
        local_vlm = dict(raw.get("local_vlm_payload") or {})
        summaries = [
            item
            for item in local_vlm.get("sceneVisualSummaries") or []
            if isinstance(item, dict)
        ]
        highlights: dict[str, str] = {}
        if not summaries:
            return highlights
        sorted_summaries = sorted(
            summaries,
            key=lambda item: safe_float(item.get("sceneNumber"), default=9999.0),
        )
        highlights["first"] = self._scene_summary_sentence(sorted_summaries[0])
        highlights["last"] = self._scene_summary_sentence(sorted_summaries[-1])
        return highlights

    def _scene_summary_sentence(self, item: dict[str, Any]) -> str:
        summary = self._compact_reference_sentence(item.get("summary"), limit=130)
        evidence_items = normalize_string_list(item.get("evidence"))[:2]
        evidence_text = self._compact_reference_sentence(" / ".join(evidence_items), limit=110)
        if summary and evidence_text:
            return f"{summary} 화면 근거: {evidence_text}"
        return summary or evidence_text

    def _compact_reference_sentence(self, value: Any, *, limit: int = 180) -> str:
        text = first_text(value)
        if not text:
            return ""
        text = " ".join(text.replace("\n", " ").split())
        if len(text) <= limit:
            return text
        for separator in (". ", "다. ", "요. ", "! ", "? "):
            index = text.find(separator)
            if 20 <= index <= limit:
                return text[: index + len(separator)].strip()
        return f"{text[:limit].rstrip()}..."

    def _build_reference_question_seed(
        self,
        *,
        hook_pattern: str,
        story_pattern: str,
        cta_pattern: str,
        emotion_pattern: str,
        message_pattern: str,
        proof_pattern: str,
    ) -> list[dict[str, str]]:
        return [
            {
                "axis": "hook",
                "insight": hook_pattern,
                "product_promotion_application": "홍보 대상 경험 후 가장 먼저 보여줄 변화, 장점, 문제 상황을 묻는다.",
            },
            {
                "axis": "story",
                "insight": story_pattern,
                "product_promotion_application": "결과 먼저, 문제 후 해결, 근거 중심 중 어떤 전개가 맞는지 묻는다.",
            },
            {
                "axis": "message",
                "insight": message_pattern,
                "product_promotion_application": "영상이 끝난 뒤 홍보 대상에 대해 남길 핵심 인식을 묻는다.",
            },
            {
                "axis": "reaction",
                "insight": emotion_pattern,
                "product_promotion_application": "구매/방문/저장 욕구, 신뢰, 공감, 댓글 반응 중 원하는 반응을 묻는다.",
            },
            {
                "axis": "proof",
                "insight": proof_pattern,
                "product_promotion_application": "사용 장면, 전후 비교, 후기/수치처럼 실제로 보여줄 수 있는 증명 소재를 묻는다.",
            },
            {
                "axis": "cta",
                "insight": cta_pattern,
                "product_promotion_application": "상세페이지, 구매, 방문, 문의, 댓글, 저장, 팔로우 등 마지막 행동을 묻는다.",
            },
        ]
