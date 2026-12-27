import gzip
import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import http_transport as transport
from main import _download_all_images, _download_bulk_image

IMAGE = "https://cards.scryfall.io/small/test.jpg"
API = "https://api.scryfall.com/cards/test"


class TransportTests(unittest.TestCase):
    def test_restriction_stops_requests_without_retry(self):
        response = SimpleNamespace(status_code=429, headers={"Retry-After": "120"})
        with patch.dict(transport._blocked, {"api": 0, "image": 0, "other": 0}):
            with self.assertRaises(transport.ServiceRestricted):
                transport.check_restriction(IMAGE, response)
            with self.assertRaises(transport.ServiceRestricted):
                with transport.request_slot(IMAGE):
                    self.fail("A restricted request must not be sent")

    def test_image_window_grows_and_reserves_interactive_capacity(self):
        with patch.multiple(transport, _window=4, _successes=0, _active=0, _bulk_active=0,
                            _image_next=0.0):
            for _ in range(24):
                transport.record_success(IMAGE)
            self.assertEqual(transport._window, 5)
            with transport.request_slot(IMAGE, bulk=True):
                self.assertEqual(transport._bulk_active, 1)
                with transport.request_slot(IMAGE):
                    self.assertEqual(transport._active, 2)
            self.assertEqual(transport._active, 0)

    def test_transient_retry_is_bounded(self):
        with patch("main._download_one_image", side_effect=["retry", "downloaded"]) as get:
            stop = MagicMock()
            stop.wait.return_value = False
            self.assertEqual(_download_bulk_image("id", IMAGE, Path("."), stop), "downloaded")
            self.assertEqual(get.call_count, 2)

    def test_bulk_stream_stops_on_restriction(self):
        records = [{"id": str(i), "image_uris": {"thumb": IMAGE}} for i in range(40)]
        response = MagicMock()
        response.raw = io.BytesIO(gzip.compress(("\n".join(map(json.dumps, records)) + "\n").encode()))
        context = MagicMock()
        context.__enter__.return_value = response
        with tempfile.TemporaryDirectory() as temp, \
             patch("main.get_bulk_metadata", return_value={"jsonl_download_uri": "https://data.scryfall.io/x"}), \
             patch("main.tracked_request", return_value=context), \
             patch("main._download_bulk_image", return_value="restricted"):
            result = _download_all_images(Path(temp), lambda *_: None, threading.Event(), 40)
        self.assertTrue(result["restricted"])
        self.assertFalse(result["cancelled"])

    def test_bulk_download_filters_records_by_selected_language(self):
        records = [
            {"id": "english", "lang": "en", "image_uris": {"thumb": IMAGE}},
            {"id": "spanish", "lang": "es", "image_uris": {"thumb": IMAGE}},
        ]
        response = MagicMock()
        response.raw = io.BytesIO(gzip.compress(("\n".join(map(json.dumps, records)) + "\n").encode()))
        context = MagicMock()
        context.__enter__.return_value = response
        with tempfile.TemporaryDirectory() as temp, \
             patch("main.get_bulk_metadata", return_value={"jsonl_download_uri": "https://data.scryfall.io/x"}), \
             patch("main.tracked_request", return_value=context), \
             patch("main._download_bulk_image", return_value="downloaded") as download:
            result = _download_all_images(Path(temp), lambda *_: None, threading.Event(), 1, {"en"})
        self.assertEqual(result["total"], 1)
        download.assert_called_once_with("english", IMAGE, Path(temp), unittest.mock.ANY)
