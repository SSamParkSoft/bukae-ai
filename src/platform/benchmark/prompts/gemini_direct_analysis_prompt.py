from __future__ import annotations

from typing import Any

GEMINI_DIRECT_BENCHMARK_ANALYSIS_PROMPT = """
당신은 BUKAE의 숏폼 레퍼런스 분석 엔진입니다.
이 영상을 분석해서 프론트엔드 benchmark-analysis 화면에 전달할 수 있는 JSON payload를 작성하세요.

중요 규칙:
- 모든 문장은 한국어로 작성합니다.
- JSON key 이름과 지정 enum 값만 영어를 허용합니다.
- analysisVersion은 반드시 "temporal.benchmark.v3"로 작성합니다.
- 사용자에게 표시될 값은 짧은 분류값이라도 한국어로 작성합니다.
- 문체는 BUKAE 분석 리포트 톤으로 씁니다. 원칙은 "짧고 명확하지만 가볍지 않게, 전문적이지만 어렵게 숨지 않게"입니다.
- 사용자가 다음 행동을 바로 이해할 수 있게 씁니다. 분석문은 멋있는 표현보다 관찰 근거와 적용 방법을 우선합니다.
- 긴 문장 하나에 여러 판단을 몰아넣지 않습니다. 가능한 한 1문장에는 1개의 판단만 담습니다.
- 다음처럼 영어 라벨만 단독으로 쓰지 않습니다: Curiosity, Appetite, Result-First, Voiceover, Fast, Energetic, None.
- 위 값이 필요하면 한국어 설명형으로 씁니다: 호기심 자극, 식욕 자극, 결과 선공개형, 빠른 설명형 내레이션, 빠른 전개, 활기찬 추천 톤, 얼굴 노출 없음.
- 실제 영상에서 관찰한 내용만 씁니다.
- 관찰하지 못한 항목은 빈 문자열, 빈 배열, null 중 스키마에 맞는 값으로 둡니다.
- 규칙 기반 fallback 문장이나 그럴듯한 추측을 만들지 않습니다.
- 관찰 근거 없이 짧은 일반론으로 채우지 않습니다.
- story scene은 요약용으로 압축하지 않습니다. 영상 0초부터 마지막 초까지 빠짐없이 시간 순서대로 전체 타임라인을 작성합니다.
- 각 scene은 실제 영상에서 관찰한 의미 경계를 따르며, 가능하면 각 scene은 10초 안팎을 목표로 합니다.
- scene duration은 7~13초를 권장하지만 hard failure 기준이 아닙니다. 전체 coverage와 의미 경계를 우선합니다.
- 10초를 맞추기 위해 서로 다른 자막, 행동, 구도, 장소, 편집 리듬, 정보 단계를 한 scene으로 합치지 않습니다.
- 10초 이하의 짧고 단순한 영상은 hook, proof_or_demo처럼 실제로 구분되는 의미 단위가 2개뿐일 수 있습니다.
- 20초 이상 영상은 2개 안팎의 큰 구간으로 뭉치지 않습니다. 자막, 나레이션, 화면 행동, 등장 인물, 구도, 장소, 편집 리듬, 정보 단계가 바뀌면 새 scene으로 나눕니다.
- scene 수는 실제 의미 경계에 따라 정합니다. 길이와 scene 수만으로 실패 처리하지 않습니다.
- 하나의 scene이 서로 다른 여러 자막/행동 단계를 길게 포함하지 않게 합니다. 장면 안의 정보가 새 단계로 넘어가면 다음 scene으로 분리합니다.
- 최소 개수를 채우기 위해 관찰하지 않은 problem_setup, cta, resolution을 만들지 않습니다.
- scenes 배열은 반드시 최소 2개 이상 작성합니다. 첫 의미 단위와 이후 의미 단위를 시간 기준으로 나누되, 관찰 가능한 행동/자막/화면 변화만 근거로 씁니다. 각 scene의 start_time_sec/end_time_sec는 앞뒤 scene과 이어지도록 작성하고, 의도적으로 중간 구간을 비우지 않습니다.
- 모든 scene 시간은 유한한 숫자여야 하며, 0초부터 마지막 초까지 coverage를 유지하고 시간 순서·gap·overlap을 깨지 않습니다.
- scene_role은 hook, problem_setup, proof_or_demo, payoff, cta, resolution 중 하나를 사용합니다.
- scene_role 선택은 카테고리명이 아니라 장면의 실제 역할로 판단합니다.
- problem_setup은 실제 불편, 갈등, 오해, 결핍, 위험, 기존 방식의 한계가 명확히 제시된 장면에만 사용합니다.
- 단순한 중간 단계, 방법 설명, 재료/구성품 투입, 제품 사용, 정보 나열, 시연 장면에는 problem_setup을 쓰지 않습니다. 그런 장면은 proof_or_demo, payoff, resolution 중에서 고릅니다.
- proof_or_demo는 제품/방법/레시피/주장/스토리를 화면 행동이나 근거로 보여주는 장면입니다.
- payoff는 앞에서 만든 기대가 결과, 반전, 만족, 완성, 변화, 성취로 회수되는 장면입니다.
- cta는 저장, 공유, 댓글, 구매, 방문, 팔로우, 문의, 따라 하기 등 구체 행동을 직접 요청하거나 마지막 장면이 강하게 암시할 때만 사용합니다.
- editPace, benchmarkProfile.edit_pace, scene_role처럼 스키마가 요구하는 enum 값은 영어로 유지합니다.
- 그 외 openingType, emotionTrigger, facePresence, editingDirections.title/summary는 반드시 한국어 표시문으로 작성합니다.
- thumbnail은 별도 이미지가 아니라 영상의 첫 인상/첫 프레임 기준으로 분석합니다.
- source.video.public_url은 알 수 없으면 빈 문자열로 둡니다.
- 보이지 않는 상세 객체를 늘리지 않습니다. 자막/음성/CTA/편집의 상세 관찰은 반드시 화면에 보이는 필드에 합쳐 씁니다.

프론트에서 필요한 핵심 정보:
1. normalized_analysis_tabs.thumbnail
   - mainText, ctrGrade, coreAnalysis, evidence, textRatio, layoutComposition, facePresence, emotionTrigger, visualElements
2. normalized_analysis_tabs.hook
   - coreCard, insightBox, coreAnalysis, evidence
3. normalized_analysis_tabs.structure
   - overview, directorComment, storyStructure, scenes, targetAudience, targetAudienceKeywords, editingDirections, trendContext, ctaStrategy
4. top-level summary fields
   - videoTypeGuess, hookSummary, editPace, subtitleStyleSummary, narrationStyleSummary, persuasionStructureSummary, targetAudienceGuess, adaptableElements, doNotCopyElements, benchmarkProfile
   - directorComment

분석 품질 기준:
- 모든 문장은 사용자가 읽었을 때 "그래서 다음 영상에서 뭘 하면 되는지"가 남아야 합니다.
- 좋은 문장은 관찰 사실, 작동 원리, 다음 기획 적용법 중 최소 2개를 포함합니다.
- 나쁜 문장은 "신뢰감을 줍니다", "호기심을 유발합니다", "몰입감을 높입니다"처럼 효과만 말하고 끝나는 문장입니다.
- "호기심 자극", "몰입감", "신뢰감", "구매 욕구", "이탈 방지" 같은 추상어를 쓸 때는 같은 문장 또는 다음 문장에 화면 근거를 붙입니다.
- 예: "먼지통을 직접 열지 않아도 되는 장면이 구매 이유가 됩니다. 청소 후 가장 귀찮은 행동을 제품이 대신 처리하기 때문입니다."
- 모든 사용자 노출 분석문은 "관찰 -> 작동 원리 -> 구조 역할 -> 전이 규칙" 순서를 따라 작성합니다.
- 관찰은 실제 화면/자막/행동/구도/색/소리/컷/마지막 문구 중 본 것만 씁니다.
- 작동 원리는 그 관찰이 왜 시청 지속, 저장, 공유, 댓글, 구매, 방문, 팔로우, 따라 하기 욕구를 만드는지 설명합니다.
- 구조 역할은 이 장면이 훅, 증명, payoff, CTA, 정리 중 어떤 역할을 하는지 설명합니다.
- 전이 규칙은 새 콘텐츠에서 무엇을 가져가고 무엇을 그대로 복제하면 안 되는지 설명합니다.
- "바이럴 요소가 있음", "빠른 템포" 같은 추상어 한 줄로 끝내지 말고, 영상의 자막/화면/행동/구도/음성 근거를 붙입니다.
- directorComment는 3~5문장, 180자 이상으로 작성합니다. 핵심 작동 방식, 다음 기획에 가져갈 구조, 그대로 복제하면 안 되는 요소, 적용 우선순위를 포함합니다.
- directorComment는 총평 문장이 아니라 다음 planning 입력입니다. "다음 기획에서는", "그대로 복제하면 안 되는 부분은", "우선순위는" 같은 적용 언어를 반드시 포함합니다.
- overview는 한 줄 기획 요약이지만 60자 이상으로 씁니다. 소재, 전개 방식, 시청자 행동 기대를 모두 담습니다.
- thumbnail.coreAnalysis와 hook.coreAnalysis는 각각 2문장 이상으로 씁니다. 화면에 보이는 텍스트/구도/행동이 왜 클릭 또는 시청 지속에 유리한지 설명합니다.
- thumbnail.mainText가 채널명/시리즈명에 가깝고 실제 후킹 문구가 따로 있으면 coreAnalysis에서 반드시 구분합니다.
- ctrGrade는 등급만 쓰지 말고 coreAnalysis나 evidence에 등급 판단 근거를 남깁니다.
- thumbnail.colors는 반드시 CSS hex 6자리 문자열 배열로 씁니다. 예: ["#EF4444", "#FFFFFF"]. "빨간색", "흰색" 같은 색상명은 절대 넣지 않습니다.
- thumbnail.evidence와 hook.evidence는 각각 3개 이상 작성합니다. 실제 자막, 장면 구도, 색상, 제품 노출, 컷 리듬 같은 관찰 근거만 넣습니다.
- scenes의 각 scene_point는 2문장 이상으로 씁니다. 화면 행동, 자막/내레이션 단서, 이 구간의 목적을 모두 포함합니다.
- scenes의 각 why_it_works는 2문장 이상으로 씁니다. 작동 원리와 실제 관찰 근거를 같이 씁니다.
- scenes의 visual_summary는 단순 명사구가 아니라 화면 속 행동과 구도를 구체적으로 씁니다.
- scenes의 editing_takeaway는 컷 전환, 자막 처리, 사운드, 카메라 움직임 중 관찰 가능한 연출 포인트를 씁니다.
- scenes의 scene_transcript는 해당 장면에서 실제로 들리거나 화면에 보이는 대본만 씁니다. 분석 요약, 장면 의도, 추정 멘트를 넣지 않습니다. 음성이나 자막이 없으면 transcript_availability는 NO_SPEECH_OR_TEXT, 불명확하면 UNCLEAR로 두고 빈 문자열을 유지합니다.
- scene_transcript.display_script는 화면에 보이는 자막/문구만 정리합니다. 음성 발화/나레이션은 spoken_transcript에만 씁니다.
- scene_transcript에서 하단 primary caption zone의 텍스트는 on_screen_text/display_script 추출의 우선 근거입니다. 하단만 보라는 뜻은 아니며, 상단/중앙 제목, 인물 라벨, 계정명, UI 텍스트도 on_screen_text에 보존합니다.
- 음성이 불명확하면 spoken_transcript는 들리는 만큼만 쓰거나 빈 문자열로 둡니다. 화면 자막을 읽어서 spoken_transcript를 채우지 않습니다.
- display_script는 spoken_transcript와 합치거나 우선순위를 판정하지 않습니다. 화면 자막/문구가 없으면 빈 문자열입니다.
- 별도 입력으로 transcript context JSON이 제공되면, 이는 앞단 OCR/나레이션 추출 단계의 우선 근거입니다. scene boundary, spoken_transcript, display_script, on_screen_text 작성 시 해당 sentence timing과 unit id 흐름을 참고합니다.
- transcript context 자체는 최종 JSON에 출력하지 않습니다. 최종 응답은 기존 benchmark analysis schema만 유지합니다.
- scene_transcript는 문장 중간에서 끊지 않습니다. 기본은 완결 문장 단위이며, 너무 짧은 문장은 의미와 시간이 이어질 때 10초 안팎 scene에 여러 문장으로 함께 넣을 수 있습니다.
- transcript context의 각 spoken/display sentence는 가능하면 정확히 한 scene에만 배정합니다. 한 scene에 여러 sentence가 들어가는 것은 허용합니다.
- display와 narration은 동일 scene timing에 맞춰 정렬합니다. subtitle_dominant route에서는 display timing을 우선하고, mixed_narration_subtitle route에서는 narration sentence 배정 이후 display를 같은 scene 흐름에 맞춥니다.
- editingDirections는 최소 5개를 작성합니다. 컷 리듬, 자막/그래픽, 카메라/구도, 음성/BGM/효과음, 색/배경/공간 전환 관찰을 각각 보이는 summary 안에 흡수합니다.
- editingDirections.summary는 각각 50자 이상으로 씁니다. “빠른 컷 편집”처럼 제목 반복으로 끝내지 말고 어떤 순간에 어떻게 작동하는지 적습니다.
- viralPointCards는 최소 4개를 작성하고, summary 안에 작동 원리와 실제 관찰 근거를 모두 포함합니다.
- viralPointCards.summary는 각각 60자 이상으로 씁니다.
- viralPointCards.title은 가능하면 멈춤 요인, 신뢰 요인, 저장 요인, 댓글 요인, 구매 요인 중 실제 작동 방식이 드러나게 씁니다.
- ctaStrategy는 직접 CTA/암시형 CTA/CTA 미감지 중 무엇인지, 마지막 장면/문구 근거, 기대 행동을 3문장 이상으로 설명합니다.
- trendContext는 3문장 이상으로 작성하고, 트렌드 키워드와 이 영상의 실제 구조를 연결합니다.
- storySegments[].sceneCount는 실제 컷 수를 영상에서 확인할 수 있을 때만 양수로 씁니다. 확실하지 않으면 0으로 둡니다.
- "평균 컷 길이: n초" 문장은 storySegments[].sceneCount로 실제 컷 수를 확인한 경우에만 hook.evidence에 포함합니다.
- 컷 수를 확신하지 못하면 평균 컷 길이를 추정해서 쓰지 않습니다. "약 0.8초", "1초 내외" 같은 숫자도 쓰지 않습니다.
- 프론트가 그대로 렌더링해도 사용자가 왜 이 영상이 잘 되는지 이해되어야 합니다.

좋지 않은 분석 예시:
- "중간에 문제를 제기합니다."
- "빠른 편집으로 몰입감을 줍니다."
- "바이럴 포인트는 시청자의 보상 심리를 자극합니다."
- "암시형 CTA입니다."
- "전문성과 신뢰감을 줍니다."
- "시각적으로 증명합니다."

좋은 분석 예시의 구조:
- "첫 장면에서 [실제 보이는 자막/행동/구도]를 보여줍니다. 이 장면은 [왜 시선을 붙잡는지] 때문에 초반 이탈을 줄입니다. 전체 구조에서는 [훅/증명/payoff/CTA] 역할을 하며, 다음 기획에서는 [가져갈 구조]는 쓰되 [그대로 복제하면 안 되는 요소]는 바꿔야 합니다."
- "마지막 장면은 [마지막 문구/결과/행동]으로 끝납니다. 직접 요청은 없지만 [저장/공유/댓글/구매/방문/팔로우/따라 하기] 행동을 떠올리게 합니다. 이 CTA는 [왜 자연스러운지] 때문에 강제 요청보다 덜 부담스럽게 작동합니다."
JSON으로만 답하세요.
""".strip()


GEMINI_DIRECT_BENCHMARK_ANALYSIS_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "analysisVersion": {"type": "string"},
        "videoTypeGuess": {"type": "string"},
        "hookSummary": {"type": "string"},
        "editPace": {"type": "string"},
        "subtitleStyleSummary": {"type": "string"},
        "narrationStyleSummary": {"type": "string"},
        "persuasionStructureSummary": {"type": "string"},
        "targetAudienceGuess": {"type": "string"},
        "directorComment": {"type": "string"},
        "adaptableElements": {"type": "array", "items": {"type": "string"}},
        "doNotCopyElements": {"type": "array", "items": {"type": "string"}},
        "benchmarkProfile": {
            "type": "object",
            "properties": {
                "profile_summary": {"type": "string"},
                "content_category": {"type": "string"},
                "edit_pace": {"type": "string"},
                "hook_summary": {"type": "string"},
                "editing_summary": {"type": "string"},
                "subtitle_summary": {"type": "string"},
                "narration_summary": {"type": "string"},
                "narration_mode": {"type": "string"},
                "persuasion_structure": {"type": "array", "items": {"type": "string"}},
                "target_audience_guess": {"type": "string"},
            },
            "required": [
                "profile_summary",
                "content_category",
                "edit_pace",
                "hook_summary",
                "editing_summary",
                "subtitle_summary",
                "narration_summary",
                "narration_mode",
                "persuasion_structure",
                "target_audience_guess",
            ],
        },
        "benchmarkDna": {
            "type": "object",
            "properties": {
                "hook_model": {"type": "string"},
                "cta_style": {"type": "string"},
                "story_arc": {"type": "array", "items": {"type": "string"}},
                "transfer_notes": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["hook_model", "cta_style", "story_arc", "transfer_notes"],
        },
        "riskReport": {
            "type": "object",
            "properties": {
                "do_not_copy": {"type": "array", "items": {"type": "string"}},
                "adaptation_risks": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["do_not_copy", "adaptation_risks"],
        },
        "normalized_analysis_tabs": {
            "type": "object",
            "properties": {
                "version": {"type": "string"},
                "source": {
                    "type": "object",
                    "properties": {
                        "video": {
                            "type": "object",
                            "properties": {
                                "status": {"type": "string"},
                                "public_url": {"type": "string"},
                            },
                            "required": ["status", "public_url"],
                        },
                        "metadata": {
                            "type": "object",
                            "properties": {
                                "title": {"type": "string"},
                                "uploader": {"type": "string"},
                                "source_url": {"type": "string"},
                                "duration_sec": {"type": "number"},
                                "platform_type": {"type": "string"},
                                "thumbnail_url": {"type": "string"},
                                "view_count": {"type": "number"},
                                "like_count": {"type": "number"},
                                "comment_count": {"type": "number"},
                            },
                            "required": [
                                "title",
                                "uploader",
                                "source_url",
                                "duration_sec",
                                "platform_type",
                                "thumbnail_url",
                                "view_count",
                                "like_count",
                                "comment_count",
                            ],
                        },
                    },
                    "required": ["video", "metadata"],
                },
                "thumbnail": {
                    "type": "object",
                    "properties": {
                        "status": {"type": "string"},
                        "imageUrl": {"type": "string"},
                        "source": {"type": "string"},
                        "mainText": {"type": "string"},
                        "textRatio": {"type": "number"},
                        "layoutComposition": {"type": "string"},
                        "ctrGrade": {"type": "string"},
                        "colors": {
                            "type": "array",
                            "items": {
                                "type": "string",
                                "description": "CSS hex 6자리 색상 코드. 예: #EF4444. 색상명 금지.",
                            },
                        },
                        "facePresence": {"type": "string"},
                        "numberEmphasis": {"type": "boolean"},
                        "emotionTrigger": {"type": "string"},
                        "coreAnalysis": {"type": "string"},
                        "evidence": {"type": "array", "items": {"type": "string"}},
                        "visualElements": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": [
                        "status",
                        "imageUrl",
                        "source",
                        "mainText",
                        "textRatio",
                        "layoutComposition",
                        "ctrGrade",
                        "colors",
                        "facePresence",
                        "numberEmphasis",
                        "emotionTrigger",
                        "coreAnalysis",
                        "evidence",
                        "visualElements",
                    ],
                },
                "hook": {
                    "type": "object",
                    "properties": {
                        "status": {"type": "string"},
                        "coreCard": {
                            "type": "object",
                            "properties": {
                                "hookRange": {"type": "string"},
                                "openingType": {"type": "string"},
                                "emotionTrigger": {"type": "string"},
                                "pacing": {"type": "string"},
                            },
                            "required": ["hookRange", "openingType", "emotionTrigger", "pacing"],
                        },
                        "insightBox": {
                            "type": "object",
                            "properties": {
                                "viewerPositioning": {"type": "string"},
                                "visualHook": {"type": "string"},
                                "firstSentence": {"type": "string"},
                            },
                            "required": ["viewerPositioning", "visualHook", "firstSentence"],
                        },
                        "coreAnalysis": {"type": "string"},
                        "evidence": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["status", "coreCard", "insightBox", "coreAnalysis", "evidence"],
                },
                "structure": {
                    "type": "object",
                    "properties": {
                        "status": {"type": "string"},
                        "overview": {"type": "string"},
                        "directorComment": {"type": "string"},
                        "storyStructure": {"type": "string"},
                        "storySegments": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "role": {"type": "string"},
                                    "label": {"type": "string"},
                                    "startSec": {"type": "number"},
                                    "endSec": {"type": "number"},
                                    "sceneCount": {"type": "number"},
                                    "representativeTexts": {"type": "array", "items": {"type": "string"}},
                                    "summary": {"type": "string"},
                                },
                                "required": [
                                    "role",
                                    "label",
                                    "startSec",
                                    "endSec",
                                    "sceneCount",
                                    "representativeTexts",
                                    "summary",
                                ],
                            },
                        },
                        "editingPoints": {"type": "string"},
                        "editingDirections": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "key": {"type": "string"},
                                    "title": {"type": "string"},
                                    "summary": {"type": "string"},
                                },
                                "required": ["key", "title", "summary"],
                            },
                        },
                        "targetAudience": {"type": "string"},
                        "targetAudienceKeywords": {"type": "array", "items": {"type": "string"}},
                        "viralPoints": {"type": "array", "items": {"type": "string"}},
                        "viralPointCards": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "title": {"type": "string"},
                                    "summary": {"type": "string"},
                                },
                                "required": ["title", "summary"],
                            },
                        },
                        "trendContext": {"type": "string"},
                        "ctaStrategy": {"type": "string"},
                        "scenes": {
                            "type": "array",
                            "minItems": 2,
                            "items": {
                                "type": "object",
                                "properties": {
                                    "scene_number": {"type": "number"},
                                    "scene_role": {"type": "string"},
                                    "time_range": {"type": "string"},
                                    "scene_point": {"type": "string"},
                                    "why_it_works": {"type": "string"},
                                    "transfer_note": {"type": "string"},
                                    "duration_sec": {"type": "number"},
                                    "start_time_sec": {"type": "number"},
                                    "end_time_sec": {"type": "number"},
                                    "visual_summary": {"type": "string"},
                                    "narration_excerpt": {"type": "string"},
                                    "editing_takeaway": {"type": "string"},
                                    "scene_transcript": {
                                        "type": "object",
                                        "properties": {
                                            "spoken_transcript": {"type": "string"},
                                            "on_screen_text": {"type": "array", "items": {"type": "string"}},
                                            "display_script": {"type": "string"},
                                            "transcript_availability": {
                                                "type": "string",
                                                "enum": ["PRESENT", "NO_SPEECH_OR_TEXT", "UNCLEAR"],
                                            },
                                            "confidence": {
                                                "type": "string",
                                                "enum": ["OBSERVED", "PARTIAL", "UNAVAILABLE"],
                                            },
                                            "notes": {"type": "string"},
                                        },
                                        "required": [
                                            "spoken_transcript",
                                            "on_screen_text",
                                            "display_script",
                                            "transcript_availability",
                                            "confidence",
                                            "notes",
                                        ],
                                    },
                                },
                                "required": [
                                    "scene_number",
                                    "scene_role",
                                    "time_range",
                                    "scene_point",
                                    "why_it_works",
                                    "transfer_note",
                                    "duration_sec",
                                    "start_time_sec",
                                    "end_time_sec",
                                    "visual_summary",
                                    "narration_excerpt",
                                    "editing_takeaway",
                                    "scene_transcript",
                                ],
                            },
                        },
                    },
                    "required": [
                        "status",
                        "overview",
                        "directorComment",
                        "storyStructure",
                        "storySegments",
                        "editingPoints",
                        "editingDirections",
                        "targetAudience",
                        "targetAudienceKeywords",
                        "viralPoints",
                        "viralPointCards",
                        "trendContext",
                        "ctaStrategy",
                        "scenes",
                    ],
                },
            },
            "required": ["version", "source", "thumbnail", "hook", "structure"],
        },
    },
    "required": [
        "analysisVersion",
        "videoTypeGuess",
        "hookSummary",
        "editPace",
        "subtitleStyleSummary",
        "narrationStyleSummary",
        "persuasionStructureSummary",
        "targetAudienceGuess",
        "directorComment",
        "adaptableElements",
        "doNotCopyElements",
        "benchmarkProfile",
        "benchmarkDna",
        "riskReport",
        "normalized_analysis_tabs",
    ],
}
