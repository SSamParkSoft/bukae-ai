import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from google.genai import types

from src.platform.benchmark.gemini_files_fallback import GeminiFilesPreparationError, uploaded_gemini_video_file
from src.platform.benchmark.gemini_video_inputs import GeminiVideoInputCandidate, GeminiVideoPartFactory


class GeminiFilesFallbackTest(unittest.TestCase):
    def file(self, state='ACTIVE', uri='https://files.example/x'):
        return types.File(uri=uri, name='files/x', state=state)

    def test_path_upload_unlinks_and_deletes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'source.mp4'
            path.write_bytes(b'video')
            client = Mock()
            client.files.upload.return_value = self.file()
            with patch('src.platform.benchmark.gemini_files_fallback.Path.read_bytes') as read_bytes:
                with uploaded_gemini_video_file(client=client, local_path=path) as candidate:
                    self.assertEqual(candidate.method, 'gemini_files_api')
                    self.assertEqual(candidate.file_uri, 'https://files.example/x')
                    self.assertFalse(path.exists())
            read_bytes.assert_not_called()
            self.assertEqual(client.files.upload.call_args.kwargs['file'], path)
            client.files.delete.assert_called_once_with(name='files/x')
            client.close.assert_not_called()

    def test_processing_waits_until_active(self):
        with tempfile.TemporaryDirectory() as directory, patch('src.platform.benchmark.gemini_files_fallback.time.sleep'):
            path = Path(directory) / 'source.mp4'
            path.touch()
            client = Mock()
            client.files.upload.return_value = self.file('PROCESSING')
            client.files.get.side_effect = [self.file('PROCESSING'), self.file()]
            with uploaded_gemini_video_file(client=client, local_path=path):
                self.assertEqual(client.files.get.call_count, 2)
            client.files.delete.assert_called_once_with(name='files/x')

    def test_slot_release_once_before_poll_and_never_touches_reused_path(self):
        events = []
        with tempfile.TemporaryDirectory() as directory, patch('src.platform.benchmark.gemini_files_fallback.time.sleep'):
            path = Path(directory) / 'source.mp4'
            path.write_bytes(b'old job')
            client = Mock()
            client.files.upload.return_value = self.file('PROCESSING')

            def release():
                events.append('release')
                path.unlink()
                path.write_bytes(b'next job')

            def poll(**kwargs):
                events.append('poll')
                self.assertEqual(path.read_bytes(), b'next job')
                return self.file()

            client.files.get.side_effect = poll
            callback = Mock(side_effect=release)
            with uploaded_gemini_video_file(client=client, local_path=path, release_local=callback, reference_analysis_id='analysis-1'):
                events.append('generate')
            callback.assert_called_once_with()
            self.assertEqual(events, ['release', 'poll', 'generate'])
            self.assertEqual(path.read_bytes(), b'next job')
            client.files.delete.assert_called_once_with(name='files/x')

    def test_release_failure_still_deletes_remote_once(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'source.mp4'
            path.touch()
            client = Mock()
            client.files.upload.return_value = self.file('PROCESSING')
            callback = Mock(side_effect=OSError('cleanup failed'))
            with self.assertRaises(RuntimeError):
                with uploaded_gemini_video_file(client=client, local_path=path, release_local=callback):
                    self.fail('cleanup failure must stop generation')
            callback.assert_called_once_with()
            client.files.get.assert_not_called()
            client.files.delete.assert_called_once_with(name='files/x')

    def test_upload_failure_releases_slot_once(self):
        client = Mock()
        client.files.upload.side_effect = OSError('upload failed')
        callback = Mock()
        with self.assertRaises(RuntimeError):
            with uploaded_gemini_video_file(client=client, local_path=Path('/unused'), release_local=callback):
                self.fail('must not yield')
        callback.assert_called_once_with()
        client.files.delete.assert_not_called()

    def test_provider_status_survives_safe_preparation_boundary(self):
        for status, expected in ((429, 'PROVIDER_RATE_LIMITED'), (503, 'PROVIDER_TEMPORARY_ERROR'), (400, 'INTERNAL')):
            for phase in ('upload', 'get'):
                with self.subTest(status=status, phase=phase):
                    client = Mock()
                    client.files.upload.return_value = self.file('PROCESSING')
                    error = RuntimeError('private provider body')
                    error.status_code = status
                    getattr(client.files, phase).side_effect = error
                    callback = Mock()
                    with patch('src.platform.benchmark.gemini_files_fallback.time.sleep'), self.assertRaises(GeminiFilesPreparationError) as caught:
                        with uploaded_gemini_video_file(client=client, local_path=Path('/unused'), release_local=callback):
                            self.fail('must not yield')
                    self.assertEqual(caught.exception.failure_code, expected)
                    self.assertNotIn('private provider body', str(caught.exception))
                    callback.assert_called_once()
                    if phase == 'get':
                        client.files.delete.assert_called_once_with(name='files/x')

    def test_local_cleanup_timeout_stays_internal(self):
        client = Mock()
        client.files.upload.return_value = self.file()
        with self.assertRaises(GeminiFilesPreparationError) as caught:
            with uploaded_gemini_video_file(client=client, local_path=Path('/unused'), release_local=Mock(side_effect=TimeoutError())):
                self.fail('must not yield')
        self.assertEqual(caught.exception.failure_code, 'INTERNAL')
        client.files.delete.assert_called_once_with(name='files/x')

    def test_invalid_state_or_missing_uri_cleans_up(self):
        for file in (self.file('FAILED'), self.file('STATE_UNSPECIFIED'), self.file(None), self.file(uri=None), SimpleNamespace(name='files/x', state='UNKNOWN', uri='https://files.example/x')):
            with self.subTest(file=file), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / 'source.mp4'
                path.touch()
                client = Mock()
                client.files.upload.return_value = file
                with self.assertRaisesRegex(RuntimeError, 'state|URI'):
                    with uploaded_gemini_video_file(client=client, local_path=path):
                        self.fail('must not yield')
                self.assertFalse(path.exists())
                client.files.delete.assert_called_once_with(name='files/x')

    def test_processing_to_failed_cleans_up(self):
        with tempfile.TemporaryDirectory() as directory, patch('src.platform.benchmark.gemini_files_fallback.time.sleep'):
            path = Path(directory) / 'source.mp4'
            path.touch()
            client = Mock()
            client.files.upload.return_value = self.file('PROCESSING')
            client.files.get.return_value = self.file('FAILED')
            with self.assertRaisesRegex(RuntimeError, 'state'):
                with uploaded_gemini_video_file(client=client, local_path=path):
                    self.fail('must not yield')
            self.assertFalse(path.exists())
            client.files.delete.assert_called_once_with(name='files/x')

    def test_active_missing_or_blank_name_never_yields(self):
        for name in (None, '', '   '):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / 'source.mp4'
                path.touch()
                client = Mock()
                client.files.upload.return_value = types.File(name=name, state='ACTIVE', uri='https://files.example/x')
                with self.assertRaisesRegex(RuntimeError, 'name is missing'):
                    with uploaded_gemini_video_file(client=client, local_path=path):
                        self.fail('must not yield')
                self.assertFalse(path.exists())
                client.files.delete.assert_not_called()

    def test_local_cleanup_failure_preserves_result_and_primary_error(self):
        for failure in ('none', 'body', 'processing'):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / 'source.mp4'
                path.touch()
                client = Mock()
                client.files.upload.return_value = self.file('FAILED' if failure == 'processing' else 'ACTIVE')
                with patch('src.platform.benchmark.gemini_files_fallback.Path.unlink', side_effect=OSError('https://secret.example/x')), patch('src.platform.benchmark.gemini_files_fallback.logger.warning') as warning:
                    if failure == 'none':
                        with uploaded_gemini_video_file(client=client, local_path=path) as candidate:
                            self.assertEqual(candidate.method, 'gemini_files_api')
                    else:
                        with self.assertRaisesRegex(ValueError if failure == 'body' else RuntimeError, 'body failed' if failure == 'body' else 'state'):
                            with uploaded_gemini_video_file(client=client, local_path=path):
                                raise ValueError('body failed')
                    self.assertNotIn('secret', str(warning.call_args_list))
                client.files.delete.assert_called_once_with(name='files/x')

    def test_processing_timeout_cleans_up(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'source.mp4'
            path.touch()
            client = Mock()
            client.files.upload.return_value = self.file('PROCESSING')
            with self.assertRaisesRegex(RuntimeError, 'timed out'):
                with uploaded_gemini_video_file(client=client, local_path=path, processing_timeout_seconds=0):
                    self.fail('must not yield')
            self.assertFalse(path.exists())
            client.files.delete.assert_called_once_with(name='files/x')

    def test_get_active_after_deadline_is_timeout(self):
        with tempfile.TemporaryDirectory() as directory, patch('src.platform.benchmark.gemini_files_fallback.time.sleep'), patch('src.platform.benchmark.gemini_files_fallback.time.monotonic', side_effect=[0, 0, 0, 181]):
            path = Path(directory) / 'source.mp4'
            path.touch()
            client = Mock()
            client.files.upload.return_value = self.file('PROCESSING')
            client.files.get.return_value = self.file('ACTIVE')
            with self.assertRaisesRegex(RuntimeError, 'timed out'):
                with uploaded_gemini_video_file(client=client, local_path=path):
                    self.fail('must not yield')
            self.assertFalse(path.exists())
            client.files.delete.assert_called_once_with(name='files/x')

    def test_upload_and_get_failure_cleanup(self):
        for stage in ('upload', 'get'):
            with self.subTest(stage=stage), tempfile.TemporaryDirectory() as directory, patch('src.platform.benchmark.gemini_files_fallback.time.sleep'):
                path = Path(directory) / 'source.mp4'
                path.touch()
                client = Mock()
                client.files.upload.return_value = self.file('PROCESSING')
                getattr(client.files, stage).side_effect = RuntimeError('https://secret.example/token')
                with self.assertRaises(RuntimeError) as raised:
                    with uploaded_gemini_video_file(client=client, local_path=path):
                        self.fail('must not yield')
                self.assertNotIn('secret', str(raised.exception))
                self.assertFalse(path.exists())
                if stage == 'get':
                    client.files.delete.assert_called_once_with(name='files/x')
                else:
                    client.files.delete.assert_not_called()

    def test_body_and_delete_failure_preserve_body_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'source.mp4'
            path.touch()
            client = Mock()
            client.files.upload.return_value = self.file()
            client.files.delete.side_effect = RuntimeError('delete failed')
            with self.assertRaisesRegex(ValueError, 'body failed'):
                with uploaded_gemini_video_file(client=client, local_path=path):
                    raise ValueError('body failed')
            client.files.delete.assert_called_once_with(name='files/x')

    def test_external_uri_uses_file_data(self):
        candidate = GeminiVideoInputCandidate(method='apify_external_uri', file_uri='https://cdn.example/v.mp4', mime_type='video/mp4')
        part = GeminiVideoPartFactory().build(video_input=candidate)
        self.assertEqual(part.file_data.mime_type, 'video/mp4')
        self.assertIsNone(getattr(part, 'inline_data', None))
