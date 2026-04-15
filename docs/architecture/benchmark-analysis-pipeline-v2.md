# Benchmark Analysis Pipeline v2

이 문서는 benchmark URL 분석을 "원본 영상 기반 evidence" 중심으로 강화하기 위한 개발 설계서다.

목표는 URL 입력 후 분석 페이지에서 아래 4개 카테고리 탭을 안정적으로 보여주는 것이다.

- 썸네일 분석
- 훅 분석
- 댓글 반응 분석
- 영상 구조 분석

댓글 반응 분석은 우선 "준비 중" 상태로 고정한다. 썸네일, 원본 영상, 씬별 캡처 이미지는 먼저 실제 데이터로 연결한다.

## 현재 판단

`bukae-ai`에는 이미 benchmark 다운로드와 분석 파이프라인의 핵심 재료가 있다.

- `src/pipeline/downloader.py`
  - YouTube는 `yt-dlp` 사용.
  - Instagram / TikTok은 `gallery-dl` 사용.
  - 쿠키 파일 연동을 지원한다.
  - 다운로드 후 H.264/AAC MP4로 정규화한다.
- `src/platform/benchmark_runtime.py`
  - benchmark URL을 받아 로컬 원본 영상을 다운로드한다.
  - vision / audio / OCR 분석을 실행한다.
  - `benchmark_breakdown`, `analysis_evidence_summary`, `deep_dive_analysis`를 조립한다.
- `src/pipeline/benchmark_breakdown.py`
  - 컷 구간, transcript, OCR 이벤트를 scene 단위 evidence로 묶는다.
- `src/pipeline/storage.py`
  - Supabase Storage 업로드 유틸이 있다.

따라서 새로 만들 핵심은 "수집된 원본/썸네일/씬 캡처 asset을 분석 결과 payload에 묶어서 프론트가 바로 렌더링할 수 있게 만드는 계층"이다.

## 제품 원칙

분석 페이지는 "무엇이 먹혔는지"를 사용자가 눈으로 확인할 수 있어야 한다.

- 텍스트 분석만 보여주지 않는다.
- 원본 영상과 씬별 캡처를 함께 보여준다.
- 썸네일은 클릭 유도력 분석 카드로 제공하되, 숏폼 특성상 첫 화면/커버 분석에 가깝게 해석한다.
- 댓글은 공식/안정 수집 전까지 본문 분석을 하지 않는다.
- 댓글 카드에는 "준비 중"과 현재 확보 가능한 반응 지표 여부를 분리해서 표시한다.

저장/재사용/노출 정책은 운영 전 별도 검토한다. 구현은 feature flag와 fallback을 둬서 기능을 끄거나 제한할 수 있어야 한다.

## 전체 파이프라인

```mermaid
flowchart TD
    A["POST benchmark URL"] --> B["BenchmarkRuntime"]
    B --> C["SourceDownloadService"]
    C --> D["source_video.mp4"]
    C --> E["source metadata"]
    C --> F["thumbnail candidate"]
    D --> G["Supabase upload: source video"]
    F --> H["Supabase upload: thumbnail image"]
    D --> I["Vision / Audio / OCR analysis"]
    I --> J["SceneDetect cuts"]
    I --> K["Transcript segments"]
    I --> L["OCR text events"]
    J --> M["SceneCaptureService"]
    D --> M
    M --> N["Supabase upload: scene captures"]
    J --> O["BenchmarkBreakdown"]
    K --> O
    L --> O
    N --> O
    O --> P["Normalized analysis tabs"]
    P --> Q["Backend persistBenchmarkAnalysis"]
    Q --> R["HTML analysis page"]
```

## 신규/변경 컴포넌트

### 1. Source metadata extraction

파일: `src/pipeline/downloader.py`

현재 `download_video(url, output_path)`는 최종 다운로드 파일 경로만 반환한다.

v2에서는 다운로드 결과를 구조화해야 한다.

```python
class SourceDownloadResult(TypedDict):
    source_url: str
    platform_type: str
    local_video_path: str
    normalized_video_path: str
    title: str | None
    description: str | None
    uploader: str | None
    duration_sec: float | None
    thumbnail_url: str | None
    thumbnail_candidates: list[dict[str, Any]]
    like_count: int | None
    comment_count: int | None
    view_count: int | None
    extractor: str
    auth_mode: str
    raw_metadata: dict[str, Any]
```

구현 방향:

- `download_video()`는 기존 호환성을 위해 유지한다.
- 새 함수 `download_video_with_metadata(url, output_path)`를 추가한다.
- YouTube는 `yt-dlp --dump-single-json` 또는 Python API를 사용한다.
- Instagram/TikTok은 현재 `gallery-dl` 다운로드를 유지하되, metadata가 부족하면 `yt-dlp` metadata-only 호출을 병행한다.
- Instagram은 쿠키가 있으면 `yt-dlp` metadata 추출 성공 가능성이 높다.
- 다운로드 실패와 metadata 실패는 분리한다.

예상 정책:

- source video 다운로드 성공, metadata 실패: 분석은 진행.
- source video 다운로드 실패, metadata 성공: 분석 실패로 처리하되 UI에는 실패 원인과 썸네일만 표시 가능.
- metadata 실패, thumbnail 없음: 썸네일 카드는 unavailable 상태로 표시.

### 2. Source asset publication

파일: `src/pipeline/storage.py`, `src/utils/storage_paths.py`

현재 source video 저장 key는 있다.

```python
def build_source_video_storage_key(job_id: str) -> str:
    return f"sources/{job_id}/source_video.mp4"
```

추가할 path:

```python
def build_thumbnail_storage_key(job_id: str) -> str:
    return f"sources/{job_id}/thumbnail.jpg"

def build_scene_capture_storage_key(job_id: str, scene_number: int) -> str:
    return f"sources/{job_id}/scene_captures/scene_{scene_number:03d}.jpg"

def build_source_metadata_storage_key(job_id: str) -> str:
    return f"sources/{job_id}/source_metadata.json"
```

업로드 대상:

- 원본 영상: `sources/{benchmarkSubmissionId}/source_video.mp4`
- 썸네일: `sources/{benchmarkSubmissionId}/thumbnail.jpg`
- 씬 캡처: `sources/{benchmarkSubmissionId}/scene_captures/scene_001.jpg`
- source metadata: `sources/{benchmarkSubmissionId}/source_metadata.json`

응답에는 storage key와 public URL을 둘 다 넣는다.

### 3. Thumbnail fetch and analysis

썸네일은 "이미지 표시 + 기획형 분석"까지 포함한다.

데이터 소스 우선순위:

1. `yt-dlp` metadata의 `thumbnail`
2. `yt-dlp` metadata의 `thumbnails[]` 후보 전체를 품질순으로 재시도
3. `yt-dlp --write-thumbnail --write-all-thumbnails --convert-thumbnails jpg`로 받은 로컬 썸네일
4. Instagram/TikTok의 `gallery-dl --dump-json`에서 발견한 이미지 URL 후보
5. 페이지 HTML의 `og:image`, `og:image:secure_url`, `twitter:image`, `twitter:image:src`, `link[rel=image_src]`
6. 원본 영상 첫 프레임 캡처 fallback

썸네일 파일 처리:

- `thumbnail_candidates`를 만들고 우선순위대로 다운로드/정규화한다.
- 각 후보가 실패하면 다음 후보로 넘어간다.
- 모든 플랫폼/메타 후보가 실패한 경우에만 첫 프레임을 fallback으로 사용한다.
- JPG로 정규화한다.
- Supabase에 업로드한다.
- `enable_benchmark_thumbnail_analysis=true`이면 정규화된 로컬 JPG를 분석 완료 전까지 보존한다.
- 분석 payload에는 uploaded public URL을 우선 제공한다.
- 썸네일 이미지가 있으면 반드시 `Gemini Vision`에 해당 JPG bytes를 넣어 `thumbnail_analysis`를 생성한다.
- Gemini 분석 실패 시에도 이미지 크기/주요 색상 기반 fallback을 남기고 파이프라인은 계속 진행한다.

썸네일 분석 필드:

```json
{
  "thumbnail": {
    "status": "available",
    "imageUrl": "",
    "storageKey": "",
    "source": "ytdlp_metadata | extracted_frame | unavailable",
    "attemptedSources": [],
    "fallbackUsed": false,
    "mainText": "",
    "textRatio": 0.0,
    "layoutComposition": "",
    "ctrGrade": {
      "grade": "B",
      "estimated": true,
      "label": "클릭 유도력 추정"
    },
    "colors": [],
    "facePresence": "visible | partial | none | unknown",
    "numberEmphasis": false,
    "emotionTrigger": "",
    "coreAnalysis": "",
    "evidence": [],
    "crossValidation": {
      "commentMatch": false,
      "reason": "댓글 본문 수집은 준비 중입니다."
    }
  }
}
```

분석 방법:

- 1차: `Gemini Vision`에 썸네일 이미지 1장을 넣어 card fields를 생성.
- 2차: Gemini 실패 시 이미지 크기/주요 색상 기반 fallback 생성.
- 이전처럼 영상 OCR / Vision 결과를 썸네일 분석값으로 우선 사용하지 않는다. 썸네일 탭은 `thumbnail_analysis`를 우선하고, 값이 없을 때만 기존 영상 OCR 추정치를 보조 fallback으로 쓴다.
- `ctrGrade`는 실제 CTR이 아니라 "클릭 유도력 추정"으로 고정 표기한다.

### 4. Scene capture service

새 파일 후보: `src/pipeline/scene_capture.py`

역할:

- `cuts[]`와 source video를 받아 씬별 대표 프레임을 추출한다.
- 각 프레임을 JPG로 저장한다.
- Supabase에 업로드한다.
- `benchmark_breakdown.scenes[]`와 `scene_evidence[]`에 image metadata를 붙인다.

대표 캡처 시점:

```python
capture_time_sec = start_time_sec + min(
    max((end_time_sec - start_time_sec) * 0.35, 0.25),
    max(end_time_sec - start_time_sec - 0.1, 0.0),
)
```

원칙:

- 씬 시작점 바로 0초는 피한다.
- 컷 전환 직후 검은 화면/전환 프레임을 피하기 위해 0.25초 이상 안쪽을 우선한다.
- 씬 길이가 매우 짧으면 midpoint를 사용한다.

ffmpeg 예시:

```bash
ffmpeg -y \
  -ss {capture_time_sec} \
  -i source_video.mp4 \
  -frames:v 1 \
  -vf "scale=720:-1" \
  scene_001.jpg
```

캡처 payload:

```json
{
  "sceneNumber": 1,
  "captureTimeSec": 0.42,
  "imageUrl": "",
  "storageKey": "",
  "status": "available",
  "width": 720,
  "height": 1280
}
```

실패 정책:

- 특정 씬 캡처 실패는 전체 분석 실패로 만들지 않는다.
- 해당 scene에 `capture.status = failed`와 `failureReason`만 넣는다.
- source video 업로드 실패도 분석은 계속 가능해야 한다.

### 5. Benchmark breakdown 확장

파일: `src/pipeline/benchmark_breakdown.py`

현재 `build_benchmark_breakdown()`은 `cuts`, transcript, OCR events를 기반으로 scene payload를 만든다.

추가 입력:

```python
scene_captures: list[dict[str, Any]] | None = None
```

각 scene에 추가:

```json
{
  "scene_number": 1,
  "start_time_sec": 0.0,
  "end_time_sec": 1.4,
  "capture": {
    "image_url": "",
    "capture_time_sec": 0.42,
    "storage_key": "",
    "status": "available"
  }
}
```

scene evidence에도 동일하게 추가한다.

이렇게 해야 프론트가 `benchmark_breakdown.scenes[]` 또는 `scene_evidence[]` 어느 쪽을 읽어도 이미지를 표시할 수 있다.

### 6. Normalized analysis tabs

분석 페이지의 primary DTO는 아래처럼 정규화한다.

```json
{
  "analysisTabs": {
    "thumbnail": {},
    "hook": {},
    "comment": {},
    "structure": {}
  }
}
```

단기에는 `analysisRawPayload.normalized_analysis_tabs`에 넣고, backend `BenchmarkAnalysisResponse`는 이후 top-level field로 승격한다.

#### 카테고리 1. 썸네일 분석

```json
{
  "title": "썸네일 분석",
  "status": "available",
  "thumbnailPart": {
    "imageUrl": "",
    "mainText": "",
    "textRatio": 0.0,
    "layoutComposition": "",
    "ctrGrade": "",
    "colors": [],
    "facePresence": "",
    "numberEmphasis": false,
    "emotionTrigger": ""
  },
  "coreAnalysis": "",
  "evidence": [],
  "crossValidation": {
    "commentStatus": "preparing",
    "summary": "댓글 본문 수집은 준비 중입니다."
  }
}
```

#### 카테고리 2. 훅 분석

```json
{
  "title": "훅 분석",
  "status": "available",
  "coreCards": {
    "hookRange": "0.00s - 1.40s",
    "openingType": "",
    "emotionTrigger": "",
    "pacing": ""
  },
  "insightBox": {
    "viewerPositioning": "",
    "visualHook": "",
    "firstSentence": ""
  },
  "coreAnalysis": "",
  "evidence": [],
  "crossValidation": {
    "commentStatus": "preparing",
    "summary": "댓글 본문 수집은 준비 중입니다."
  }
}
```

데이터 소스:

- 첫 scene
- `hook_signal_metrics`
- `windowed_hook_metrics`
- 첫 transcript segment
- 첫 OCR event
- `gemini_vision_analysis.hook_strategy`

#### 카테고리 3. 댓글 반응 분석

```json
{
  "title": "댓글 반응 분석",
  "status": "preparing",
  "audienceAnalysis": {
    "targetAudienceSignal": "댓글 본문 수집 준비 중입니다."
  },
  "commentAnalysis": {
    "sentimentRatio": null,
    "conversionComments": null,
    "topThemes": [],
    "keywords": [],
    "requestPatterns": [],
    "confusionPoints": []
  },
  "coreAnalysis": "댓글 본문 수집은 아직 활성화하지 않았습니다.",
  "evidence": [],
  "availableMetrics": {
    "commentCount": 439,
    "likeCount": 21410,
    "viewCount": null
  }
}
```

중요:

- 댓글 본문을 억지로 긁지 않는다.
- `comment_count`, `like_count`는 metadata로만 표시 가능하다.
- 감성 비율 등은 실제 댓글 본문이 없으면 `null` 또는 empty로 둔다.

#### 카테고리 4. 영상 구조 분석

```json
{
  "title": "영상 구조 분석",
  "status": "available",
  "overview": "",
  "storyStructure": "",
  "editingPoints": "",
  "targetAudience": "",
  "viralPoints": "",
  "trendContext": "",
  "ctaStrategy": "",
  "sceneFlow": [
    {
      "sceneNumber": 1,
      "sceneRole": "hook",
      "startTimeSec": 0.0,
      "endTimeSec": 1.4,
      "imageUrl": "",
      "visualSummary": "",
      "subtitleTexts": [],
      "narrationSummary": "",
      "whyItWorks": "",
      "transferNote": ""
    }
  ]
}
```

데이터 소스:

- `benchmark_breakdown.scenes[]`
- `scene_evidence[]`
- `scene_pacing_metrics`
- `sequence_pattern_metrics`
- `text_rhythm_metrics`
- `voice_style_metrics`
- `deep_dive_analysis`

## Runtime integration

파일: `src/platform/benchmark_runtime.py`

현재 흐름:

```python
download_video(source_url, local_video_path)
run_analysis_tasks(...)
build_benchmark_breakdown(...)
build_grounded_deep_dive_analysis(...)
build_benchmark_analysis_response(...)
```

v2 흐름:

```python
download_result = download_video_with_metadata(source_url, local_video_path)
source_video_asset = publish_source_video(download_result.normalized_video_path)
thumbnail_asset = publish_thumbnail(download_result.thumbnail_candidates)
thumbnail_analysis = analyze_thumbnail_image(thumbnail_asset.local_path)

vision_results, audio_ocr_results = run_analysis_tasks(...)
scene_captures = capture_and_publish_scenes(local_video_path, cuts)

benchmark_breakdown = build_benchmark_breakdown(
    cuts=cuts,
    transcript_segments=...,
    text_events=...,
    scene_captures=scene_captures,
)

normalized_tabs = build_normalized_analysis_tabs(
    source_asset=source_video_asset,
    thumbnail_asset=thumbnail_asset,
    thumbnail_analysis=thumbnail_analysis,
    source_metadata=download_result,
    benchmark_breakdown=benchmark_breakdown,
    analysis_metrics=...,
)

analysis_raw_payload = {
    ...,
    "source_asset": source_video_asset,
    "thumbnail_asset": thumbnail_asset,
    "thumbnail_analysis": thumbnail_analysis,
    "scene_captures": scene_captures,
    "normalized_analysis_tabs": normalized_tabs,
}
```

## Backend contract changes

단기:

- `analysisRawPayload.normalized_analysis_tabs`
- `analysisRawPayload.source_asset`
- `analysisRawPayload.thumbnail_asset`
- `analysisRawPayload.thumbnail_analysis`
- `analysisRawPayload.scene_captures`

중기:

- `BenchmarkAnalysisResponse.thumbnail`
- `BenchmarkAnalysisResponse.hook`
- `BenchmarkAnalysisResponse.comment`
- `BenchmarkAnalysisResponse.structure`
- `BenchmarkAnalysisResponse.sourceVideo`

프론트는 먼저 `analysisRawPayload.normalized_analysis_tabs`를 읽고, top-level field가 생기면 그쪽을 우선한다.

## HTML analysis page plan

분석 페이지는 4개 탭으로 구성한다.

탭 순서:

1. 썸네일 분석
2. 훅 분석
3. 댓글 반응 분석
4. 영상 구조 분석

상단 공통 영역:

- 원본 영상 플레이어
- 분석 상태
- 기획 설정으로 이동 CTA

원본 영상 플레이어:

- `source_asset.publicUrl`이 있으면 `<video controls>` 표시.
- 없으면 source URL 링크만 표시.

썸네일 탭:

- 좌측: 썸네일 이미지
- 우측: 메인 텍스트, 텍스트 비율, 레이아웃, 추정 CTR, 색상, 얼굴 노출, 숫자 강조, 감정유발
- 하단: 핵심분석, 근거, 댓글 교차 검증 준비 중

훅 탭:

- 핵심카드 4개
- 인사이트 박스 3개
- 첫 scene capture 이미지
- 핵심분석과 근거

댓글 탭:

- 준비 중 카드
- 가능하면 `commentCount`, `likeCount`, `viewCount` 표시
- 감성/전환/키워드는 비활성 상태 표시

영상 구조 탭:

- 영상 개요/스토리/편집/타겟/바이럴/트렌드/CTA
- 아래에 scene cards 표시
- 각 scene card는 캡처 이미지 + scene summary + 자막 + 내레이션 + 왜 먹히는지 + 가져올 점을 포함한다.

## Feature flags

```text
ENABLE_BENCHMARK_SOURCE_VIDEO_PUBLICATION=true
ENABLE_BENCHMARK_THUMBNAIL_PUBLICATION=true
ENABLE_BENCHMARK_THUMBNAIL_ANALYSIS=true
ENABLE_BENCHMARK_SCENE_CAPTURE_PUBLICATION=true
ENABLE_BENCHMARK_COMMENT_BODY_ANALYSIS=false
```

댓글 본문 분석은 명시적으로 false에서 시작한다.

## Failure handling

- source video 다운로드 실패
  - benchmark analysis 실패 처리.
  - 사용자에게 인증 쿠키 필요 여부를 명확히 표시.
- source video 업로드 실패
  - 분석은 계속.
  - 원본 영상 플레이어만 비활성화.
- thumbnail 다운로드/업로드 실패
  - 썸네일 탭은 fallback 상태.
  - 원본 영상 첫 프레임 캡처를 thumbnail fallback으로 사용.
- scene capture 일부 실패
  - 해당 scene image만 비활성화.
  - scene text analysis는 유지.
- comment body unavailable
  - 댓글 탭은 준비 중.
  - metadata count만 표시.

## Security and operational notes

- 쿠키 파일은 git에 절대 포함하지 않는다.
- 쿠키 파일 경로만 환경변수로 주입한다.
- 로그에 쿠키 내용, signed CDN URL 전체, Authorization header를 출력하지 않는다.
- source video와 scene capture는 project/submission id 기준으로 격리한다.
- 저장된 원본 영상과 캡처 asset은 추후 retention 정책을 둔다.
- 브라우저 자동화 scraping은 v2 범위에서 제외한다.

## Implementation checklist

- [ ] `SourceDownloadResult` 타입 추가
- [ ] `download_video_with_metadata()` 추가
- [ ] Instagram cookies + `yt-dlp` metadata fallback 추가
- [ ] source video Supabase publication 추가
- [ ] thumbnail fetch / normalize / upload 추가
- [ ] `build_thumbnail_storage_key()` 추가
- [ ] `build_scene_capture_storage_key()` 추가
- [ ] `src/pipeline/scene_capture.py` 추가
- [ ] scene capture unit test 추가
- [ ] `build_benchmark_breakdown(..., scene_captures=...)` 확장
- [ ] `build_normalized_analysis_tabs()` 추가
- [ ] `analysisRawPayload.normalized_analysis_tabs` 저장
- [ ] backend harness mapper가 normalized tabs를 우선 읽도록 수정
- [ ] HTML analysis page를 4-tab layout으로 전환
- [ ] 댓글 탭은 준비 중 상태로 고정
- [ ] 원본 영상 player 표시
- [ ] scene card에 capture image 표시
- [ ] fixture에도 thumbnail/source/scene capture placeholder 추가
- [ ] `scripts/check_agent_docs.py` 통과
- [ ] downloader / scene capture / runtime tests 추가

## Priority

### P0

- source video publication
- scene capture publication
- 영상 구조 탭의 scene image 표시

### P1

- thumbnail publication
- 썸네일 탭 기본 분석
- 훅 탭 정규화

### P2

- backend top-level DTO 승격
- frontend fallback 제거
- 댓글 metadata 표시

### P3

- 댓글 본문 분석
- Instagram/TikTok 댓글 공식/권한 기반 수집 검토
