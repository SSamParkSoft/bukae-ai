from __future__ import annotations

import re
from collections import Counter
from typing import Any

from src.agent.graph_state import AgentState
from src.agent.interview_slots import create_trace_entry
from src.utils.status_logger import logger

_ROLE_PATTERNS = (
    "대통령",
    "후보",
    "대표",
    "의원",
    "장관",
    "총리",
    "배우",
    "가수",
    "유튜버",
    "인플루언서",
    "BJ",
    "MC",
    "감독",
)


def infer_person_identity_hint_node(state: AgentState) -> AgentState:
    job_id = state.get("job_id", "unknown")
    texts = _collect_identity_texts(state)
    candidates = _extract_role_candidates(texts)
    if not candidates:
        return {"person_identity_hint": {"status": "none", "candidate_name": "", "confidence": 0.0, "evidence": [], "safe_phrase": ""}}

    (name, role), count = candidates.most_common(1)[0]
    evidence = _collect_evidence_lines(texts, name, role)
    source_count = len({source for source, _ in evidence})
    confidence = min(0.9, 0.45 + (0.15 * min(count, 2)) + (0.1 * max(source_count - 1, 0)))
    status = "high" if confidence >= 0.78 else "medium" if confidence >= 0.6 else "none"
    if status == "none":
        report = {
            "status": "none",
            "candidate_name": "",
            "role": "",
            "confidence": confidence,
            "evidence": [],
            "safe_phrase": "",
        }
        return {"person_identity_hint": report}

    safe_role = f" {role}" if role else ""
    report = {
        "status": status,
        "candidate_name": name,
        "role": role,
        "confidence": round(confidence, 2),
        "evidence": [line for _, line in evidence[:3]],
        "safe_phrase": f"'{name}{safe_role}' 관련 장면으로 보일 가능성이 있습니다.",
    }
    logger.info(f"[{job_id}] 🧷 [Identity Hint] {report['safe_phrase']} (confidence={report['confidence']:.2f})")
    return {
        "person_identity_hint": report,
        "trace_log": [
            create_trace_entry(
                "PERSON_IDENTITY_HINT",
                candidate_name=name,
                role=role,
                confidence=report["confidence"],
                status=status,
            )
        ],
    }


def _collect_identity_texts(state: AgentState) -> list[tuple[str, str]]:
    skeleton = dict(state.get("skeleton_data", {}) or {})
    gemini = dict(skeleton.get("gemini_vision_analysis", {}) or {})
    audio = dict(skeleton.get("audio_metrics", {}) or {})
    text_metrics = dict(skeleton.get("text_metrics", {}) or {})
    product_info = dict(state.get("product_info", {}) or {})

    texts: list[tuple[str, str]] = []
    for key in ("core_summary", "hook_strategy", "story_structure", "visual_style", "detected_content_type"):
        value = str(gemini.get(key, "")).strip()
        if value:
            texts.append((f"gemini:{key}", value))

    transcript = str(audio.get("transcript_preview", "")).strip()
    if transcript:
        texts.append(("audio:transcript_preview", transcript))

    for text in text_metrics.get("detected_texts", []) or []:
        cleaned = str(text).strip()
        if cleaned:
            texts.append(("ocr:detected_texts", cleaned))

    for key in ("client_request", "productInfoText", "product_info_text"):
        value = str(product_info.get(key, "")).strip()
        if value:
            texts.append((f"product_info:{key}", value))
    return texts


def _extract_role_candidates(texts: list[tuple[str, str]]) -> Counter:
    candidates: Counter = Counter()
    for _, text in texts:
        for role in _ROLE_PATTERNS:
            pattern = rf"([가-힣]{{2,4}})\s*{re.escape(role)}"
            for match in re.finditer(pattern, text):
                name = match.group(1).strip()
                if len(name) >= 2:
                    candidates[(name, role)] += 1
    return candidates


def _collect_evidence_lines(texts: list[tuple[str, str]], name: str, role: str) -> list[tuple[str, str]]:
    evidence: list[tuple[str, str]] = []
    for source, text in texts:
        if name in text and role in text:
            evidence.append((source, text[:180]))
    return evidence
