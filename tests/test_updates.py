import hashlib
import io
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from update_service import (Release, UpdateError, download_update, parse_release,
                            verify_file, version_tuple)
from app_version import RELEASE_REPOSITORY


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.data = b"verified installer contents"
        self.digest = hashlib.sha256(self.data).hexdigest()
        self.release = Release("1.2.0", "v1.2.0", "Changes",
                               f"https://github.com/{RELEASE_REPOSITORY}/releases/tag/v1.2.0",
                               "MTG-Collection-Tracker-Setup.exe", self.digest, len(self.data))

    def test_version_and_asset_validation(self):
        data = {"tag_name": "v1.2.0", "body": "Changes",
                "assets": [{"name": self.release.asset, "digest": "sha256:" + self.digest,
                            "size": len(self.data)}]}
        result = parse_release(data, current="1.1.9", asset_name=self.release.asset)
        self.assertEqual(result, self.release)
        self.assertIsNone(parse_release(data, current="1.2.0", asset_name=self.release.asset))
        data["assets"][0]["digest"] = None
        unverified = parse_release(data, current="1.0.0", asset_name=self.release.asset)
        assert unverified is not None
        self.assertFalse(unverified.asset)
        data["prerelease"] = True
        self.assertIsNone(parse_release(data, current="1.0.0"))
        with self.assertRaises(UpdateError):
            version_tuple("1.2.0-rc1")

    def test_download_verify_and_reuse(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.iter_content.return_value = [self.data[:5], self.data[5:]]
        with tempfile.TemporaryDirectory() as temp, patch("update_service.requests.get", return_value=response) as get:
            path = download_update(self.release, Path(temp), threading.Event())
            assert path is not None
            self.assertEqual(path.read_bytes(), self.data)
            verify_file(path, self.digest, len(self.data))
            self.assertEqual(download_update(self.release, Path(temp), threading.Event()), path)
            get.assert_called_once()

    def test_corruption_and_cancel_never_leave_installer(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.iter_content.return_value = [b"x" * len(self.data)]
        with tempfile.TemporaryDirectory() as temp, patch("update_service.requests.get", return_value=response):
            folder = Path(temp)
            with self.assertRaises(UpdateError):
                download_update(self.release, folder, threading.Event())
            self.assertEqual(list(folder.rglob("*.part")), [])
            self.assertEqual(list(folder.rglob("*.exe")), [])
            cancel = threading.Event()
            cancel.set()
            self.assertIsNone(download_update(self.release, folder, cancel))
            self.assertEqual(list(folder.rglob("*.part")), [])

    def test_untrusted_asset_is_rejected(self):
        bad = Release("1.2.0", "v1.2.0", "", "", "../evil.exe", self.digest, len(self.data))
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(UpdateError):
                download_update(bad, Path(temp), threading.Event())
