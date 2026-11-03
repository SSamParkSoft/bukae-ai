import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests
from urllib3.exceptions import ReadTimeoutError

from src.platform.benchmark.trusted_video_download import download_trusted_video_uri
from src.platform.benchmark.gemini_video_routing import select_gemini_video_route
from src.platform.benchmark.source_materializer import BenchmarkSourceMaterializationError

MP4 = b'\x00\x00\x00\x18ftypisom\x00\x00\x00\x00isommp42'


class TrustedVideoDownloadTest(unittest.TestCase):
    def route(self):
        return select_gemini_video_route(uri='https://cdn.example/v.mp4?token=secret', timeout_seconds=5)

    def test_route_size_boundaries_and_does_not_read_body(self):
        for size, method, reason in ((15_000_000, 'direct', 'size_within_limit'), (15_000_001, 'files_api', 'size_exceeds_limit')):
            response = self.response(**{'Content-Length': str(size)})
            with self.subTest(size=size), patch('src.platform.benchmark.gemini_video_routing.requests.get', return_value=response) as get:
                route = self.route()
                self.assertEqual((route.method, route.size_bytes, route.reason), (method, size, reason))
                self.assertEqual(get.call_args.kwargs['headers'], {'Range': 'bytes=0-255', 'Accept-Encoding': 'identity'})
                self.assertTrue(get.call_args.kwargs['stream'])
                self.assertFalse(get.call_args.kwargs['allow_redirects'])
                self.assertEqual(get.call_args.kwargs['timeout'], (5, 5))
                response.iter_content.assert_not_called()
                response.__exit__.assert_called_once()

    def test_route_206_uses_content_range_total(self):
        response = self.response(status=206, **{'Content-Range': 'bytes 0-255/15000001', 'Content-Length': '256'})
        with patch('src.platform.benchmark.gemini_video_routing.requests.get', return_value=response):
            route = self.route()
            self.assertEqual((route.method, route.size_bytes), ('files_api', 15_000_001))

    def test_route_real_response_closes_without_streaming_body(self):
        response = requests.Response()
        response.status_code = 200
        response.headers['Content-Length'] = '15000000'
        response.raw = Mock()
        with patch('src.platform.benchmark.gemini_video_routing.requests.get', return_value=response):
            self.assertEqual(self.route().method, 'direct')
        response.raw.stream.assert_not_called()
        response.raw.read.assert_not_called()
        response.raw.close.assert_called_once()

    def test_route_unknown_headers_use_files_api(self):
        cases = [(200, headers) for headers in ({}, {'Content-Length': '0'}, {'Content-Length': '-1'}, {'Content-Length': '1.5'}, {'Content-Length': '+10'}, {'Content-Length': '12, 12'}, {'Content-Length': '10', 'Content-Encoding': 'gzip'})]
        cases += [(206, {'Content-Length': '256', **headers}) for headers in ({}, {'Content-Range': 'bytes 0-255/*'}, {'Content-Range': 'bytes 0-255/0'}, {'Content-Range': 'bytes 0-255/255'}, {'Content-Range': 'bytes 255-0/1000'}, {'Content-Range': 'wrong 0-255/1000'}, {'Content-Range': 'bytes 0-255/garbage'})]
        for status, headers in cases:
            response = self.response(status=status, **headers)
            with self.subTest(status=status, headers=headers), patch('src.platform.benchmark.gemini_video_routing.requests.get', return_value=response):
                route = self.route()
                self.assertEqual((route.method, route.size_bytes, route.reason), ('files_api', None, 'size_unknown'))
                response.__exit__.assert_called_once()

    def test_route_redirects_validate_and_close_each_response(self):
        first = self.response(status=302, Location='/other.mp4')
        second = self.response(**{'Content-Length': '100', 'Content-Encoding': 'identity'})
        with patch('src.platform.benchmark.gemini_video_routing.requests.get', side_effect=[first, second]) as get:
            self.assertEqual(self.route().method, 'direct')
            self.assertEqual(get.call_count, 2)
            self.assertEqual(get.call_args.args[0], 'https://cdn.example/other.mp4')
        first.__exit__.assert_called_once()
        second.__exit__.assert_called_once()
        for location in ('http://cdn.example/x', 'https://user:pass@cdn.example/x', 'https://[secret', ''):
            response = self.response(status=302, Location=location)
            with self.subTest(location=location), patch('src.platform.benchmark.gemini_video_routing.requests.get', return_value=response) as get:
                with self.assertRaises(BenchmarkSourceMaterializationError):
                    self.route()
                self.assertEqual(get.call_count, 1)
                response.__exit__.assert_called_once()

    def test_route_redirect_limit_and_http_errors_are_source_failures(self):
        for status in (204, 403, 416, 500, 302):
            response = self.response(status=status, Location='/loop')
            with self.subTest(status=status), patch('src.platform.benchmark.gemini_video_routing.requests.get', return_value=response) as get:
                with self.assertRaises(BenchmarkSourceMaterializationError) as raised:
                    self.route()
                self.assertEqual(raised.exception.http_status, status)
                self.assertEqual(get.call_count, 6 if status == 302 else 1)
                self.assertEqual(response.__exit__.call_count, get.call_count)
                self.assertNotIn('secret', str(raised.exception))

    def test_route_network_errors_are_typed_and_sanitized(self):
        for error, reason in ((requests.Timeout('https://secret.example'), 'timeout'), (requests.ConnectionError(ReadTimeoutError(None, 'https://secret.example', 'timeout')), 'timeout'), (requests.ConnectionError('https://secret.example'), 'download_failed'), (requests.RequestException('https://secret.example'), 'download_failed')):
            with self.subTest(reason=reason), patch('src.platform.benchmark.gemini_video_routing.requests.get', side_effect=error) as get:
                with self.assertRaises(BenchmarkSourceMaterializationError) as raised:
                    self.route()
                self.assertEqual(raised.exception.reason, reason)
                self.assertNotIn('secret', str(raised.exception))
                get.assert_called_once()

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
