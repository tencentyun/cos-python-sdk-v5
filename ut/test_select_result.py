# -*- coding=utf-8
import io
import struct
import unittest
import zlib

from requests import Response

from qcloud_cos.select_event_stream import EventStream


def _event(kind, payload=b''):
    headers = b''
    for name, value in ((b':message-type', b'event'), (b':event-type', kind)):
        headers += struct.pack('>B', len(name)) + name
        headers += struct.pack('>BH', 7, len(value)) + value
    prelude = struct.pack('>II', len(payload) + len(headers) + 16, len(headers))
    message = prelude + struct.pack('>I', zlib.crc32(prelude) & 0xffffffff) + headers + payload
    return message + struct.pack('>I', zlib.crc32(message) & 0xffffffff)


def _stream(*frames):
    response = Response()
    response.raw = io.BytesIO(b''.join(frames))
    return EventStream(response)


class TestSelectResult(unittest.TestCase):
    def test_only_concatenates_records_in_order(self):
        stream = _stream(_event(b'Records', b'\x00\xff'),
                         _event(b'Cont'), _event(b'Records', b''),
                         _event(b'Records', b'row\n'), _event(b'End'))
        self.assertEqual(stream.get_select_result(), b'\x00\xffrow\n')

    def test_no_records_returns_empty_bytes(self):
        self.assertEqual(_stream(_event(b'End')).get_select_result(), b'')
