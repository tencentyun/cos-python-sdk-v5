# -*- coding=utf-8
import io
import os
import shutil
import tempfile
import unittest

import requests

from qcloud_cos.streambody import StreamBody


class TestStreamBodyDownload(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.directory)
        self.target = os.path.join(self.directory, 'object')

    def body(self, stream, length):
        response = requests.Response()
        response.raw = stream
        response.headers['Content-Length'] = str(length)
        return StreamBody(response)

    def test_interrupted_read_removes_partial_file_and_preserves_destination(self):
        failure = IOError('connection lost')

        class InterruptedStream(io.BytesIO):
            def read(self, size):
                if self.tell():
                    raise failure
                return super(InterruptedStream, self).read(size)

        with open(self.target, 'wb') as output:
            output.write(b'previous')
        body = self.body(InterruptedStream(b'part'), 10)
        with self.assertRaises(IOError) as raised:
            body.get_stream_to_file(self.target)

        self.assertIs(raised.exception, failure)
        with open(self.target, 'rb') as saved:
            self.assertEqual(saved.read(), b'previous')
        self.assertEqual(os.listdir(self.directory), ['object'])

    def test_failed_move_removes_temporary_file(self):
        os.mkdir(self.target)
        with self.assertRaises(OSError):
            self.body(io.BytesIO(b'data'), 4).get_stream_to_file(self.target)
        self.assertTrue(os.path.isdir(self.target))
        self.assertEqual(os.listdir(self.directory), ['object'])

    @unittest.skipUnless(hasattr(os, 'replace'), 'requires os.replace')
    def test_failed_replacement_keeps_existing_file(self):
        from unittest.mock import patch

        with open(self.target, 'wb') as output:
            output.write(b'previous')
        failure = OSError('cannot move file')
        with patch.object(os, 'rename', side_effect=failure), patch.object(os, 'replace', side_effect=failure):
            with self.assertRaises(OSError) as raised:
                self.body(io.BytesIO(b'data'), 4).get_stream_to_file(self.target)

        self.assertIs(raised.exception, failure)
        with open(self.target, 'rb') as saved:
            self.assertEqual(saved.read(), b'previous')
        self.assertEqual(os.listdir(self.directory), ['object'])

    def test_complete_download_replaces_existing_file(self):
        with open(self.target, 'wb') as output:
            output.write(b'previous')
        self.body(io.BytesIO(b'data'), 4).get_stream_to_file(self.target)
        with open(self.target, 'rb') as saved:
            self.assertEqual(saved.read(), b'data')
        self.assertEqual(os.listdir(self.directory), ['object'])

    def test_incomplete_download_removes_partial_file_in_both_modes(self):
        for direct in (False, True):
            with self.assertRaises(IOError):
                self.body(io.BytesIO(b'part'), 10).get_stream_to_file(self.target, disable_tmp_file=direct)
            self.assertEqual(os.listdir(self.directory), [])
