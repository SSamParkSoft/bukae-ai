import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from src.pipeline.storage import upload_to_supabase


class StorageTest(unittest.TestCase):
    def test_upload_to_supabase_reuses_existing_resource_on_duplicate(self):
        with tempfile.NamedTemporaryFile(delete=False) as temp_file:
            temp_file.write(b"hello")
            local_path = Path(temp_file.name)

        storage_client = Mock()
        storage_client.upload.side_effect = RuntimeError(
            "{'statusCode': 409, 'error': Duplicate, 'message': The resource already exists}"
        )
        storage_client.get_public_url.return_value = "https://cdn.example.com/videos/artifacts/job/guide.json"
        supabase = Mock()
        supabase.storage.from_.return_value = storage_client

        try:
            with patch("src.pipeline.storage.get_supabase_client", return_value=supabase):
                public_url = upload_to_supabase(str(local_path), "videos/artifacts/job/guide.json")
        finally:
            local_path.unlink(missing_ok=True)

        self.assertEqual(public_url, "https://cdn.example.com/videos/artifacts/job/guide.json")


if __name__ == "__main__":
    unittest.main()
