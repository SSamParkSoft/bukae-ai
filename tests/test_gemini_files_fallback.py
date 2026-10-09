import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from google.genai import types

from src.platform.benchmark.gemini_files_fallback import uploaded_gemini_video_file
from src.utils.concurrency import _thread_limiter
from src.utils.settings import Settings, settings
from src.platform.benchmark.gemini_video_inputs import GeminiVideoInputCandidate, GeminiVideoPartFactory


class GeminiFilesFallbackTest(unittest.TestCase):
    def file(self, state='ACTIVE', uri='https://files.example/x'):
        return types.File(uri=uri, name='files/x', state=state)

    def test_default_allows_ten_uploads_and_blocks_eleventh_until_release(self):
        self.assertEqual(Settings.model_fields['gemini_files_fallback_concurrency'].default, 10)
        semaphore = _thread_limiter('gemini.files_fallback', 10)
        acquire = semaphore.acquire
        waiting = threading.Event()
        ten_entered = threading.Event()
        eleventh_entered = threading.Event()
        releases = [threading.Event() for _ in range(11)]
        lock = threading.Lock()
        active = 0
        peak = 0

        def observed_acquire():
            if acquire(blocking=False):
                return True
            waiting.set()
            return acquire()

        def upload(index, **kwargs):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
                if active == 10:
                    ten_entered.set()
                if index == 10:
                    eleventh_entered.set()
            try:
                if not releases[index].wait(5):
                    raise RuntimeError('test upload release timed out')
                return self.file()
            finally:
                with lock:
                    active -= 1

        with tempfile.TemporaryDirectory() as directory, patch.object(settings, 'gemini_files_fallback_concurrency', 10), patch.object(semaphore, 'acquire', side_effect=observed_acquire):
            def run(index):
                path = Path(directory) / f'{index}.mp4'
                path.touch()
                client = Mock()
                client.files.upload.side_effect = lambda **kwargs: upload(index, **kwargs)
                with uploaded_gemini_video_file(client=client, local_path=path):
                    pass

            with ThreadPoolExecutor(max_workers=11) as executor:
                futures = []
                try:
                    futures.extend(executor.submit(run, index) for index in range(10))
                    self.assertTrue(ten_entered.wait(5), 'ten uploads must overlap')
                    futures.append(executor.submit(run, 10))
                    self.assertTrue(waiting.wait(5), 'eleventh must wait for shared permit')
                    self.assertFalse(eleventh_entered.is_set())
                    releases[0].set()
                    self.assertTrue(eleventh_entered.wait(5), 'released permit must admit eleventh')
                    self.assertEqual(peak, 10)
                finally:
                    for release in releases:
                        release.set()
                for future in futures:
                    future.result(timeout=5)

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

    def test_upload_semaphore_released_before_processing_poll(self):
        events = []
        @contextmanager
        def limit(*args):
            events.append('enter')
            try:
                yield
            finally:
                events.append('exit')
        with tempfile.TemporaryDirectory() as directory, patch('src.platform.benchmark.gemini_files_fallback.thread_concurrency_limit', side_effect=limit), patch('src.platform.benchmark.gemini_files_fallback.time.sleep', side_effect=lambda _: events.append('sleep')):
            path = Path(directory) / 'source.mp4'
            path.touch()
            client = Mock()
            client.files.upload.side_effect = lambda **kwargs: (events.append('upload'), self.file('PROCESSING'))[1]
            client.files.get.side_effect = lambda **kwargs: (events.append('get'), self.file('ACTIVE'))[1]
            with uploaded_gemini_video_file(client=client, local_path=path):
                events.append('generation')
                self.assertEqual(events, ['enter', 'upload', 'exit', 'sleep', 'get', 'generation'])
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
