import os
import base64
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from src.pipeline.downloader import SourceDownloadResult
from src.pipeline.thumbnail_analysis import analyze_thumbnail_image


class ThumbnailAnalysisTest(unittest.IsolatedAsyncioTestCase):
    async def test_analyze_thumbnail_image_uses_image_bytes_and_model_result(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = os.path.join(temp_dir, "thumbnail.jpg")
            tiny_jpeg = base64.b64decode(
                "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////"
                "////////////////////////////////////////////2wBDAf//////////////////////////////////////////////////////////////////////////////////////"
                "//////////////////////////////////////////wAARCAABAAEDASIAAhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAX/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/"
                "9oADAMBAAIQAxAAAAH/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/9oACAEBAAEFAqf/xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oACAEDAQE/AT//xAAUEQEAAAAAAAAA"
                "AAAAAAAAAAAA/9oACAECAQE/AT//xAAUEAEAAAAAAAAAAAAAAAAAAAAA/9oACAEBAAY/Al//xAAUEAEAAAAAAAAAAAAAAAAAAAAA/9oACAEBAAE/IV//2gAMAwEA"
                "AhEDEQA/AK//xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oACAEDAQE/EH//xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oACAECAQE/EH//xAAUEAEAAAAAAAAAAAAAAAAAAAAA/"
                "9oACAEBAAE/EH//2Q=="
            )
            with open(image_path, "wb") as image_file:
                image_file.write(tiny_jpeg)

            model_result = {
                "mainText": "3초만 보세요",
                "textRatio": 0.42,
                "layoutComposition": "상단 숫자, 중앙 인물, 하단 보조 문구",
                "ctrGrade": "A",
                "facePresence": "있음",
                "numberEmphasis": True,
                "emotionTrigger": "호기심",
                "coreAnalysis": "숫자와 얼굴을 동시에 써서 초반 클릭 동기를 만듭니다.",
                "evidence": ["상단에 숫자 3이 크게 보임", "중앙에 얼굴이 보임"],
                "visualElements": ["숫자", "얼굴"],
            }

            with patch(
                "src.pipeline.thumbnail_analysis.llm_client.generate_thumbnail_analysis_async",
                new=AsyncMock(return_value=model_result),
            ) as analyze_mock:
                result = await analyze_thumbnail_image(
                    job_id="job-1",
                    thumbnail_asset={
                        "source": "metadata_thumbnail",
                        "local_path": image_path,
                        "dominant_colors": ["#f01e1e"],
                    },
                    source_metadata=SourceDownloadResult(
                        source_url="https://www.instagram.com/reel/demo",
                        platform_type="Instagram",
                        local_video_path="/tmp/source.mp4",
                    ),
                )

            self.assertEqual(result["status"], "ready")
            self.assertEqual(result["mainText"], "3초만 보세요")
            self.assertEqual(result["textRatio"], 0.42)
            self.assertEqual(result["ctrGrade"], "A")
            self.assertEqual(result["facePresence"], "있음")
            self.assertTrue(result["numberEmphasis"])
            analyze_mock.assert_awaited_once()
            self.assertGreater(len(analyze_mock.await_args.kwargs["image_bytes"]), 0)


if __name__ == "__main__":
    unittest.main()
