# -*- coding: utf-8 -*-
import io

import crcmod
import pytest

from qcloud_cos.cos_client import CosS3Client
from qcloud_cos.cos_exception import CosClientError
from qcloud_cos.resumable_downloader import ResumableDownLoader
from qcloud_cos.streambody import StreamBody


class Response(object):
    def __init__(self, data):
        self.headers = {'Content-Length': str(len(data))}
        self.raw = io.BytesIO(data)

    def iter_content(self, size):
        return iter(lambda: self.raw.read(size), b'')


class Client(object):
    def __init__(self, data):
        self.data = data
        self.calls = 0

    def get_object(self, Range, **kwargs):
        self.calls += 1
        start, end = map(int, Range.split('=')[1].split('-'))
        return {'Body': StreamBody(Response(self.data[start:end + 1]))}


def download(client, path, expected, enable_crc=True):
    crc = crcmod.mkCrcFun(0x142F0E1EBA9EA3693, initCrc=0, xorOut=0xffffffffffffffff, rev=True)
    info = {'Content-Length': str(len(expected)), 'ETag': 'etag', 'Last-Modified': 'now',
            'x-cos-hash-crc64ecma': str(crc(expected))}
    ResumableDownLoader(client, 'bucket', 'key', str(path), info, max_thread=1,
                         enable_crc=enable_crc, dump_record_dir=str(path.parent / 'records')).start()


@pytest.mark.parametrize('existing', [True, False])
def test_crc_mismatch_does_not_publish_bad_data_and_retry_downloads_again(tmp_path, existing):
    dest = tmp_path / 'object'
    if existing:
        dest.write_bytes(b'previous')
    client = Client(b'bad')
    with pytest.raises(CosClientError, match='mismatch'):
        download(client, dest, b'new')
    if existing:
        assert dest.read_bytes() == b'previous'
    else:
        assert not dest.exists()

    client.data = b'new'
    download(client, dest, b'new')
    assert client.calls == 2
    assert dest.read_bytes() == b'new'
    assert not list((tmp_path / 'records').iterdir())
    assert not list(tmp_path.glob('object_*'))


def test_disabled_crc_keeps_existing_behavior(tmp_path):
    dest = tmp_path / 'object'
    dest.write_bytes(b'previous')
    download(Client(b'new'), dest, b'old', enable_crc=False)
    assert dest.read_bytes() == b'new'


def test_multipart_download_checks_crc_before_replacing_destination(tmp_path):
    dest = tmp_path / 'object'
    dest.write_bytes(b'previous')
    expected = b'x' * (1024 * 1024) + b'y'
    crc = crcmod.mkCrcFun(0x142F0E1EBA9EA3693, initCrc=0, xorOut=0xffffffffffffffff, rev=True)
    client = Client(expected[:-1] + b'z')
    client.head_object = lambda *args: {
        'Content-Length': str(len(expected)), 'ETag': 'etag', 'Last-Modified': 'now',
        'x-cos-hash-crc64ecma': str(crc(expected))}
    with pytest.raises(CosClientError, match='mismatch'):
        CosS3Client.download_file(client, 'bucket', 'key', str(dest), PartSize=1,
                                  MAXThread=2, EnableCRC=True, DumpRecordDir=str(tmp_path / 'records'))
    assert dest.read_bytes() == b'previous'
    assert not list((tmp_path / 'records').iterdir())
    assert not list(tmp_path.glob('object_*'))
