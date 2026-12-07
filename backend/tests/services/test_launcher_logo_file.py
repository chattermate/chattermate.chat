"""
Copyright 2024-2026 ChatterMate

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
"""

import io
import threading
import time
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image

from app.core import s3
from app.services import file_storage, launcher_logo_file
from app.services.launcher_logo import process_logo
from app.services.launcher_logo_file import (
    LogoFile,
    LogoUnavailable,
    _SizeBoundedCache,
    image_content_type,
    logo_file,
)


@pytest.fixture(autouse=True)
def _empty_cache():
    launcher_logo_file.clear()


def _image(fmt):
    buffer = io.BytesIO()
    Image.new('RGB', (4, 4), (10, 20, 30)).save(buffer, format=fmt)
    return buffer.getvalue()


class TestImageContentType:
    @pytest.mark.parametrize("fmt,expected", [("WEBP", "image/webp"), ("PNG", "image/png"), ("JPEG", "image/jpeg")])
    def test_known_images(self, fmt, expected):
        assert image_content_type(_image(fmt)) == expected

    def test_a_processed_upload_is_webp(self):
        logo = process_logo(_big_png())
        assert image_content_type(logo.content) == "image/webp"

    @pytest.mark.parametrize("content", [b"", b"<svg/>", b"<html>", b"GIF89a", b"RIFF\x00\x00\x00\x00WAVE"])
    def test_anything_else_is_refused(self, content):
        assert image_content_type(content) is None


def _big_png():
    buffer = io.BytesIO()
    Image.new('RGBA', (128, 128), (10, 20, 30, 255)).save(buffer, format='PNG')
    return buffer.getvalue()


class TestLogoFile:
    def test_reads_once_then_serves_from_memory(self):
        webp = _image("WEBP")
        with patch.object(launcher_logo_file, "read_upload_capped", return_value=webp) as read:
            first = logo_file("https://s3.amazonaws.com/b/agents/o/a.webp")
            second = logo_file("https://s3.amazonaws.com/b/agents/o/a.webp")
        assert first is second
        assert first.content == webp and first.content_type == "image/webp"
        read.assert_called_once()

    def test_a_new_address_is_a_new_read(self):
        with patch.object(launcher_logo_file, "read_upload_capped", side_effect=[_image("WEBP"), _image("PNG")]):
            assert logo_file("a.webp").content_type == "image/webp"
            assert logo_file("b.png").content_type == "image/png"

    def test_the_etag_follows_the_bytes(self):
        with patch.object(launcher_logo_file, "read_upload_capped", side_effect=[_image("WEBP"), _image("PNG")]):
            assert logo_file("a").etag != logo_file("b").etag

    def test_a_failed_read_is_not_retried_for_a_while(self):
        with patch.object(launcher_logo_file, "read_upload_capped",
                          side_effect=[OSError("gone"), _image("WEBP")]) as read:
            with pytest.raises(LogoUnavailable):
                logo_file("a")
            with pytest.raises(LogoUnavailable):
                logo_file("a")
            assert read.call_count == 1
            with patch.object(launcher_logo_file.time, "monotonic",
                              return_value=time.monotonic() + launcher_logo_file.FAILURE_RETRY_SECONDS + 1):
                assert logo_file("a").content_type == "image/webp"

    def test_one_read_per_logo_at_a_time(self):
        started, release = threading.Event(), threading.Event()
        calls = []

        def slow_read(stored, max_bytes):
            calls.append(stored)
            started.set()
            release.wait(5)
            return _image("WEBP")

        results = []
        with patch.object(launcher_logo_file, "read_upload_capped", side_effect=slow_read):
            first = threading.Thread(target=lambda: results.append(logo_file("a")))
            first.start()
            started.wait(5)
            second = threading.Thread(target=lambda: results.append(logo_file("a")))
            second.start()
            time.sleep(0.2)  # the second request is now waiting on the first's read
            assert len(results) == 0
            release.set()
            first.join(5)
            second.join(5)
        assert calls == ["a"]
        assert len(results) == 2 and results[0] is results[1]

    def test_a_request_behind_a_slow_read_gives_up(self):
        lock = launcher_logo_file._load_lock("a")
        lock.acquire()
        try:
            with patch.object(launcher_logo_file, "LOAD_WAIT_SECONDS", 0.01), \
                    patch.object(launcher_logo_file, "read_upload_capped") as read, \
                    pytest.raises(LogoUnavailable):
                logo_file("a")
            read.assert_not_called()
        finally:
            lock.release()

    def test_bytes_that_are_not_an_image_are_unavailable(self):
        with patch.object(launcher_logo_file, "read_upload_capped", return_value=b"<script>"):
            with pytest.raises(LogoUnavailable):
                logo_file("a")


class TestSizeBoundedCache:
    @staticmethod
    def _logo(size):
        return LogoFile(content=b"x" * size, content_type="image/webp", etag='"e"')

    def test_drops_the_least_recently_used_past_the_cap(self):
        cache = _SizeBoundedCache(max_bytes=10)
        cache.put("a", self._logo(4))
        cache.put("b", self._logo(4))
        cache.get("a")
        cache.put("c", self._logo(4))
        assert cache.get("b") is None
        assert cache.get("a") and cache.get("c")

    def test_putting_a_key_twice_counts_it_once(self):
        cache = _SizeBoundedCache(max_bytes=10)
        cache.put("a", self._logo(6))
        cache.put("a", self._logo(6))
        cache.put("b", self._logo(4))
        assert cache.get("a") and cache.get("b")


class TestReadUploadCapped:
    def test_reads_a_local_upload(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "uploads" / "agents" / "o").mkdir(parents=True)
        (tmp_path / "uploads" / "agents" / "o" / "a.webp").write_bytes(b"12345")
        assert file_storage.read_upload_capped("/api/v1/uploads/agents/o/a.webp", 5) == b"12345"

    def test_refuses_a_local_upload_over_the_cap(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "uploads" / "agents").mkdir(parents=True)
        (tmp_path / "uploads" / "agents" / "a.webp").write_bytes(b"123456")
        with pytest.raises(file_storage.UploadTooLarge):
            file_storage.read_upload_capped("/api/v1/uploads/agents/a.webp", 5)

    def test_an_s3_address_reads_from_s3(self):
        with patch.object(file_storage, "read_s3_object", return_value=b"ok") as read:
            assert file_storage.read_upload_capped("https://s3.amazonaws.com/b/k", 5) == b"ok"
        read.assert_called_once_with("https://s3.amazonaws.com/b/k", 5)


class TestReadS3Object:
    def test_the_quick_client_has_short_timeouts(self):
        with patch("boto3.client") as build:
            s3.get_s3_quick_read_client.cache_clear()
            s3.get_s3_quick_read_client()
            s3.get_s3_quick_read_client.cache_clear()
        config = build.call_args.kwargs["config"]
        assert config.connect_timeout <= 2 and config.read_timeout <= 5
        assert config.retries == {"max_attempts": 2}

    @staticmethod
    def _client(content):
        client = MagicMock()
        client.get_object.return_value = {"Body": io.BytesIO(content)}
        return client

    def test_asks_for_one_byte_past_the_cap(self):
        client = self._client(b"abc")
        with patch.object(s3, "get_s3_quick_read_client", return_value=client), \
                patch.object(s3.settings, "S3_BUCKET", "app.example.com"):
            assert s3.read_s3_object("https://s3.amazonaws.com/app.example.com/agents/o/a.webp", 5) == b"abc"
        client.get_object.assert_called_once_with(
            Bucket="app.example.com", Key="agents/o/a.webp", Range="bytes=0-5")

    def test_refuses_an_object_over_the_cap(self):
        with patch.object(s3, "get_s3_quick_read_client", return_value=self._client(b"123456")), \
                patch.object(s3.settings, "S3_BUCKET", "app.example.com"), \
                pytest.raises(s3.S3ObjectTooLarge):
            s3.read_s3_object("https://s3.amazonaws.com/app.example.com/a.webp", 5)

    def test_never_fetches_from_another_bucket(self):
        client = self._client(b"abc")
        with patch.object(s3, "get_s3_quick_read_client", return_value=client), \
                patch.object(s3.settings, "S3_BUCKET", "app.example.com"), \
                pytest.raises(ValueError):
            s3.read_s3_object("https://s3.amazonaws.com/someone-else/a.webp", 5)
        client.get_object.assert_not_called()
