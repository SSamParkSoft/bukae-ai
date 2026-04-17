# Benchmark Analysis Runtime

이 문서는 현재 benchmark URL 분석 화면과 `analysisRawPayload.normalized_analysis_tabs`의 런타임 계약을 정리한다.

이전 개발 계획서의 구현 완료 내용을 현재 상태 기준으로 압축한 문서다. 신규 작업 체크리스트가 아니라, 프론트/백엔드/AI가 맞춰야 하는 현재 동작 명세로 유지한다.

## 사용자 흐름

```mermaid
flowchart TD
    A["Benchmark URL 입력"] --> B["원본 영상 다운로드"]
    B --> C["썸네일 / 메타데이터 확보"]
    B --> D["Vision / Audio / OCR 분석"]
    D --> E["씬별 컷 / 자막 / 발화 evidence 생성"]
    C --> F["썸네일 분석 탭"]
    D --> G["훅 분석 탭"]
    E --> H["영상 구조 분석 탭"]
    F --> I["normalized_analysis_tabs"]
    G --> I
    H --> I
    I --> J["backend persistence"]
    J --> K["agent-test analysis page"]
```

## 분석 탭 구성

현재 분석 화면은 3개 탭을 기준으로 한다.

1. 썸네일 분석
2. 훅 분석
3. 영상 구조 분석

댓글 반응 분석은 현재 화면에서 제외한다. 공식/안정 수집 경로가 확정될 때까지 댓글 탭, 댓글 교차검증 문구, 댓글 감성/전환/요청 패턴 지표를 노출하지 않는다.

## 탭 payload 계약

### `thumbnail`

썸네일 이미지가 존재하면 반드시 썸네일 이미지를 우선 분석한다. 썸네일이 없어서 첫 프레임 fallback을 사용한 경우에는 `fallbackUsed=true`와 `source`로 대체 사실을 드러낸다.

```json
{
  "status": "ready",
  "imageUrl": "https://...",
  "storageKey": "sources/{benchmarkSubmissionId}/thumbnail.jpg",
  "source": "metadata_thumbnail",
  "attemptedSources": ["ytdlp_thumbnail", "opengraph_image"],
  "fallbackUsed": false,
  "mainText": "영상에 보이는 핵심 문구",
  "textRatio": 0.42,
  "layoutComposition": "중앙 텍스트 + 제품 클로즈업",
  "ctrGrade": {
    "grade": "B",
    "estimated": true,
    "label": "클릭 유도력 추정"
  },
  "colors": ["#111111", "#ffffff"],
  "facePresence": "visible",
  "numberEmphasis": false,
  "emotionTrigger": "손해 회피",
  "coreAnalysis": "썸네일이 어떤 기대 또는 문제를 제시하는지 설명한다.",
  "evidence": ["중앙에 큰 텍스트가 배치됨"],
  "visualElements": [],
  "imageSize": {}
}
```

금지:

- 실제 댓글 원문 없이 `crossValidation`을 만들지 않는다.
- 실제 CTR 데이터 없이 `ctrGrade`를 확정 성과처럼 표현하지 않는다.

### `hook`

훅 탭은 첫 장면, 초반 컷 밀도, 첫 자막, 첫 문장, 감정 자극을 함께 보여준다.

```json
{
  "status": "ready",
  "coreCard": {
    "durationSec": 3.0,
    "openingType": "문제 제기형 훅",
    "emotionTrigger": "손해 회피",
    "pacing": "빠른 템포"
  },
  "insightBox": {
    "viewerPositioning": "문제를 겪는 잠재 사용자",
    "visualHook": "중앙 대형 자막과 제품 클로즈업",
    "firstSentence": "이거 모르면 손해입니다"
  },
  "coreAnalysis": "초반에 어떤 이유로 스크롤 정지를 유도하는지 설명한다.",
  "evidence": [
    "첫 씬 타입: Hook",
    "전체 컷 밀도: 5.1 cuts/10s",
    "첫 자막: 이거 모르면 손해입니다"
  ]
}
```

금지:

- 댓글 원문 없이 훅-댓글 반응 교차 검증을 표시하지 않는다.

### `structure`

영상 구조 분석은 영어 enum이나 내부 metric을 그대로 노출하지 않고, 사용자가 이해할 수 있는 한글 기획 언어로 확장해 보여준다.

```json
{
  "status": "ready",
  "overview": "상품 홍보형 성격의 레퍼런스로, 빠른 템포와 높은 자막 밀도를 함께 사용합니다.",
  "storyStructure": "훅 → 문제 제기 → 사용 장면/데모 → 행동 유도. 처음에는 시청자가 겪을 법한 문제를 바로 고정하고...",
  "storySegments": [
    {
      "role": "problem",
      "label": "PROBLEM",
      "startSec": 2.37,
      "endSec": 21.12,
      "sceneCount": 13,
      "summary": "문제 인지 구간입니다. 13개 장면을 통해 불편함과 맥락을 반복 자막/내레이션으로 각인시킵니다."
    }
  ],
  "editingPoints": "평균 컷 길이는 약 1.9초, 10초당 컷 밀도는 약 5.1회입니다...",
  "editingDirections": [
    { "key": "cut", "title": "컷", "summary": "평균 컷 길이는 약 1.9초, 10초당 컷 밀도는 약 5.1회입니다." },
    { "key": "graphic", "title": "그래픽", "summary": "자막과 화면 텍스트로 핵심 메시지를 보강합니다." },
    { "key": "bgm", "title": "BGM", "summary": "고밀도 보이스오버가 화면 정보와 함께 리듬을 만듭니다." },
    { "key": "emphasis", "title": "강조", "summary": "반복 자막, 대표 프레임, 핵심 오브젝트로 강조점을 만듭니다." }
  ],
  "targetAudience": "상품 홍보형에 관심이 있고 짧은 시간 안에 효용을 확인하려는 시청자가 핵심 타겟입니다.",
  "targetAudienceKeywords": ["20~30대", "패션 관심층", "청바지 핏 고민", "트렌드 업데이트"],
  "viralPoints": [
    "초반 문제 제기: 시작하자마자 해결해야 할 상황을 던져 시청자가 그냥 넘기기 전에 이유를 제공합니다."
  ],
  "viralPointCards": [
    {
      "title": "자기 점검 훅",
      "mechanism": "내 상황에 해당되는지 확인하려는 자기진단 욕구",
      "summary": "시청자가 자신의 상황과 비교하게 만들어 스크롤 이탈을 늦춥니다.",
      "evidence": "초반 OCR, scene, transcript 근거를 연결합니다."
    }
  ],
  "trendContext": "상품 홍보형 레퍼런스에서는 초반 이해 속도가 중요합니다...",
  "ctaStrategy": "마지막에는 시청자가 더 알아보거나 구매/신청 페이지로 이동하도록 클릭 행동을 만드는 구조입니다.",
  "scenes": []
}
```

출력 원칙:

- `hook > problem > demo > cta`처럼 raw 구조를 그대로 보여주지 않는다.
- `balanced_pacing`, `text_driven`, `dense_voiceover`, `click_through` 같은 내부 enum은 한글 설명으로 변환한다.
- 타겟층이 비어 있어도 “아직 없습니다”로 끝내지 않고, 카테고리/자막/스토리 구조를 근거로 보수적 추론을 제공한다.
- 씬별 캡처와 원본 상세는 `scenes[]`에 보존하되, 구조 분석 UI는 `storySegments[]`를 우선 사용해 연속된 같은 역할의 씬을 4~6개 전개 구간으로 압축한다.
- `editingDirections[]`는 항상 `컷`, `그래픽`, `BGM`, `강조` 4개 항목만 제공한다.
- deep dive Gemini가 생성한 `intrinsic_analysis.target_audience_profile`과 `target_audience_keywords`가 있으면 구조 탭의 `targetAudience`, `targetAudienceKeywords`를 보강한다.
- deep dive Gemini가 생성한 `intrinsic_analysis.viral_point_cards`가 있으면 구조 탭의 `viralPointCards`와 `viralPoints`를 보강한다. 카드에는 제목, 반응 메커니즘, 한 문장 요약, 실제 근거를 포함한다.
- merged OCR subtitle timeline이 있으면 hook/structure/CTA 설명 문구에도 직접 반영해, 초반 자막 압박과 마지막 행동 유도 자막 고정을 사용자에게 노출한다.

## Source / asset 정책

분석 runtime은 다음 asset을 우선 연결한다.

- 원본 영상: 분석 페이지 player용
- 썸네일 이미지: 썸네일 분석 탭용
- 씬별 캡처: 구조 분석과 scene evidence용
- FrameBank summary: GPU 고도화 실험용 dense frame sampling 요약

전체 FrameBank 또는 모든 중간 프레임을 장기 보관하지 않는다. public URL은 UI에 필요한 대표 asset에만 붙인다.

`FRAMEBANK_ENABLED=true`인 경우 `analysisRawPayload.frame_bank_summary`와 `skeleton_data.frame_bank_summary`가 생성된다. 현재 단계에서는 object detection 보강, OCR 보강, scene capture 재사용, CLIP 분류까지 FrameBank를 우선 연결하고, 이 모드에서는 legacy low-fps YOLO/OCR 경로를 생략한다. CLIP은 FrameBank가 준비되지 않았을 때만 기존 representative-frame 추출로 fallback한다.
OCR 결과의 `text_events`는 더 이상 단순 시점 목록이 아니라 `start_time_sec`, `end_time_sec`, `duration_sec`, `emphasis`, `occurrence_count`를 포함한 merged subtitle timeline으로 유지한다.
또한 scene capture는 가능하면 FrameBank에서 같은 scene의 가장 가까운 프레임을 먼저 재사용하고, 적절한 frame이 없을 때만 원본 영상에서 다시 캡처한다.
`analysis_evidence_summary`에는 OCR 기반 `key_points`, `hook_summary`, `proof_summary`, `cta_summary`가 함께 담기며, benchmark deep dive prompt는 별도의 `ocr_timeline_summary` 입력으로 hook 자막 압박과 CTA 자막 고정 강도를 해석한다. 또한 deep dive normalize/fallback 단계는 이 OCR 근거를 `hook_breakdown`, `viral_point_breakdown`, `analysis_summary_long`, `benchmark_deep_dive_long`에 직접 보강해 결과 본문이 빈약해지지 않게 유지한다.
CLIP 결과는 이제 단순 `clip_category`와 `clip_confidence`만 남기지 않고, `clip_frame_evidence[]`, `clip_evidence_summary.summary_line`, `representative_frames[]`를 함께 유지한다. 이 근거는 `analysis_evidence_summary.visual_summary`와 benchmark deep dive prompt / normalize / fallback 단계에도 직접 연결되어, 어떤 시각 문법이 반복됐는지 본문에서 바로 읽을 수 있게 한다.

## Feature flags

```env
ENABLE_BENCHMARK_SOURCE_VIDEO_PUBLICATION=true
ENABLE_BENCHMARK_THUMBNAIL_PUBLICATION=true
ENABLE_BENCHMARK_THUMBNAIL_ANALYSIS=true
ENABLE_BENCHMARK_SCENE_CAPTURE_PUBLICATION=true
ENABLE_BENCHMARK_COMMENT_BODY_ANALYSIS=false
FRAMEBANK_ENABLED=false
ANALYSIS_GPU_RESERVE_COUNT=0
```

`ENABLE_BENCHMARK_COMMENT_BODY_ANALYSIS=false`인 동안에는 댓글 관련 탭과 교차검증 UI를 만들지 않는다.
shared GPU 서버에서 `bukae-backend/worker` 인코딩 reserve를 남길 때는 `ANALYSIS_GPU_RESERVE_COUNT=1` 이상으로 두고, `analysis_execution`과 actor pool 모두 이 값을 반영해 병렬도를 낮춘다.

## 실패 처리

- source video publication 실패
  - 원본 player는 비활성화하고 텍스트 분석은 유지한다.
- thumbnail unavailable
  - 썸네일 탭은 unavailable 또는 first-frame fallback 상태를 명확히 표시한다.
- thumbnail analysis 실패
  - 이미지 URL은 유지하고 분석 문구만 fallback한다.
- scene capture 일부 실패
  - 해당 scene image만 비활성화하고 scene text/evidence는 유지한다.
- comment body unavailable
  - 댓글 탭과 교차검증 문구를 표시하지 않는다.

## 다음 확장 지점

- backend top-level DTO로 `normalized_analysis_tabs` 승격
- frontend fallback 제거
- 공식/권한 기반 댓글 수집 가능성 재검토
- `gpu-video-analysis-advancement-plan.md`의 FrameBank / GPU lane 설계와 연결
