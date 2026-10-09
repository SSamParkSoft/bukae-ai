import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests
from urllib3.exceptions import ReadTimeoutError

from src.platform.benchmark.trusted_video_download import download_trusted_video_uri

MP4 = b'\x00\x00\x00\x18ftypisom\x00\x00\x00\x00isommp42'


class TrustedVideoDownloadTest(unittest.TestCase):
    def response(self, chunks=(MP4,), status=200, content_type='video/mp4', **headers):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=None)
        response.status_code = status
        response.headers = {'Content-Type': content_type, **headers}
        response.iter_content.return_value = iter(chunks)
        return response

    def download(self, directory, **kwargs):
        return download_trusted_video_uri(uri=kwargs.pop('uri', 'https://cdn.example/v.mp4?token=secret'), output_dir=Path(directory), timeout_seconds=5, max_bytes=kwargs.pop('max_bytes', 100), **kwargs)

    def test_streams_split_mp4_and_octet_stream(self):
        with tempfile.TemporaryDirectory() as directory, patch('src.platform.benchmark.trusted_video_download.requests.get', return_value=self.response((MP4[:6], b'', MP4[6:]), content_type='application/octet-stream')) as get:
            path = self.download(directory)
            self.assertEqual(path.read_bytes(), MP4)
            self.assertEqual(path.name, 'source.mp4')
            self.assertTrue(get.call_args.kwargs['stream'])

    def test_rejects_invalid_uri_without_request(self):
        for uri in ('http://cdn.example/x', 'https://u:p@cdn.example/x', 'https:///x'):
            with self.subTest(uri=uri), tempfile.TemporaryDirectory() as directory, patch('src.platform.benchmark.trusted_video_download.requests.get') as get:
                with self.assertRaisesRegex(Exception, 'trusted video URI is invalid'):
                    self.download(directory, uri=uri)
                get.assert_not_called()

    def test_http_errors_keep_status_without_uri(self):
        for status in (400, 403, 404, 429, 500):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as directory, patch('src.platform.benchmark.trusted_video_download.requests.get', return_value=self.response(status=status)):
                with self.assertRaisesRegex(Exception, f'HTTP {status}') as raised:
                    self.download(directory)
                self.assertNotIn('secret', str(raised.exception))
                self.assertEqual(raised.exception.http_status, status)
                self.assertEqual(raised.exception.reason, 'http_error')
                self.assertFalse((Path(directory) / 'source.mp4').exists())

    def test_rejects_empty_nonvideo_and_false_video_type(self):
        for chunks, content_type in (((), 'video/mp4'), ((b'<html>no</html>',), 'video/mp4'), ((b'{"error":1}',), 'application/json'), ((MP4,), 'text/html'), ((b'not-video',), 'application/octet-stream')):
            with self.subTest(chunks=chunks), tempfile.TemporaryDirectory() as directory, patch('src.platform.benchmark.trusted_video_download.requests.get', return_value=self.response(chunks, content_type=content_type)):
                with self.assertRaisesRegex(Exception, 'empty|not MP4|content type'):
                    self.download(directory)
                self.assertFalse((Path(directory) / 'source.mp4').exists())

    def test_size_limit_removes_partial_file(self):
        with tempfile.TemporaryDirectory() as directory, patch('src.platform.benchmark.trusted_video_download.requests.get', return_value=self.response((MP4, b'x' * 100))):
            with self.assertRaisesRegex(Exception, 'size limit'):
                self.download(directory, max_bytes=30)
            self.assertFalse((Path(directory) / 'source.mp4').exists())

    def test_rejects_image_brands_and_inconsistent_ftyp(self):
        for payload in (
            b'\x00\x00\x00\x18ftypheic\x00\x00\x00\x00heicmif1',
            b'\x00\x00\x00\x18ftypavif\x00\x00\x00\x00avifmif1',
            b'\x00\x00\x00\x0cftypisom',
            b'\x00\x00\x00\x28' + MP4[4:],
            b'\x00\x00\x00\x17' + MP4[4:],
        ):
            with self.subTest(payload=payload), tempfile.TemporaryDirectory() as directory, patch('src.platform.benchmark.trusted_video_download.requests.get', return_value=self.response((payload,), content_type='application/octet-stream')):
                with self.assertRaisesRegex(Exception, 'not MP4'):
                    self.download(directory)
                self.assertFalse((Path(directory) / 'source.mp4').exists())

    def test_stream_timeout_removes_partial_file(self):
        response = self.response()
        def chunks():
            yield MP4
            raise requests.Timeout('https://cdn.example/?secret')
        response.iter_content.return_value = chunks()
        with tempfile.TemporaryDirectory() as directory, patch('src.platform.benchmark.trusted_video_download.requests.get', return_value=response):
            with self.assertRaisesRegex(Exception, 'timed out') as raised:
                self.download(directory)
            self.assertNotIn('secret', str(raised.exception))
            self.assertEqual(raised.exception.reason, 'timeout')
            self.assertFalse((Path(directory) / 'source.mp4').exists())

    def test_https_redirect_and_rejects_http_redirect(self):
        with tempfile.TemporaryDirectory() as directory, patch('src.platform.benchmark.trusted_video_download.requests.get', side_effect=[self.response(status=302, Location='https://other.cdn.example/video'), self.response()]) as get:
            self.download(directory)
            self.assertEqual(get.call_count, 2)
        with tempfile.TemporaryDirectory() as directory, patch('src.platform.benchmark.trusted_video_download.requests.get', return_value=self.response(status=302, Location='http://cdn.example/video')) as get:
            with self.assertRaisesRegex(Exception, 'URI is invalid'):
                self.download(directory)
            self.assertEqual(get.call_count, 1)

    def test_real_response_wrapped_read_timeout_is_timeout(self):
        response = requests.Response()
        response.status_code = 200
        response.headers['Content-Type'] = 'video/mp4'
        response.raw = Mock()
        response.raw.stream.side_effect = ReadTimeoutError(None, 'https://secret.example', 'stream timed out')
        with tempfile.TemporaryDirectory() as directory, patch('src.platform.benchmark.trusted_video_download.requests.get', return_value=response):
            with self.assertRaisesRegex(Exception, 'timed out') as raised:
                self.download(directory)
            self.assertEqual(raised.exception.reason, 'timeout')
            self.assertNotIn('secret', str(raised.exception))
            self.assertFalse((Path(directory) / 'source.mp4').exists())
