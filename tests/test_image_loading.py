import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSize
from PySide6.QtWidgets import QApplication

from card_browser import ImageGrid, ThumbnailLoader
from http_transport import RequestCancelled, request_slot
from tracker_gui import TrackerWindow


class ImageLoadingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_thumbnails_load_in_order_one_at_a_time(self):
        started = []
        first_started = threading.Event()
        release = threading.Event()
        finished = threading.Event()

        def load(card_id, *_args, **_kwargs):
            started.append(card_id)
            if card_id == "first":
                first_started.set()
                release.wait(2)
            if card_id == "third":
                finished.set()
            return None

        with tempfile.TemporaryDirectory() as temp, patch("card_browser.load_preview", side_effect=load):
            loader = ThumbnailLoader(Path(temp))
            try:
                loader.set_visible(1, ["first", "second", "third"])
                self.assertTrue(first_started.wait(2))
                time.sleep(0.05)
                self.assertEqual(started, ["first"])
                release.set()
                self.assertTrue(finished.wait(2))
                self.assertEqual(started, ["first", "second", "third"])
            finally:
                release.set()
                loader.stop()

    def test_download_slot_can_be_cancelled_while_waiting(self):
        from unittest.mock import patch
        cancel = threading.Event()
        waiting = threading.Event()
        results = []
        url = "https://cards.scryfall.io/test.jpg"
        def worker():
            waiting.set()
            try:
                with request_slot(url, bulk=True, cancel=cancel):
                    results.append("acquired")
            except RequestCancelled:
                results.append("cancelled")
        with patch("http_transport._window", 1), request_slot(url):
            thread = threading.Thread(target=worker)
            thread.start()
            self.assertTrue(waiting.wait(2))
            cancel.set()
            thread.join(2)
        self.assertEqual(results, ["cancelled"])

    def test_grid_placeholder_and_preview_size(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            window = TrackerWindow(p / "db", p / "catalog", p / "images", startup=False)
            try:
                self.assertFalse(hasattr(window, "catalog_browser"))
                grid = ImageGrid(window.thumb_loader)
                grid.set_rows([{"card_id": "test", "name": "Test"}])
                self.assertFalse(grid.item(0).icon().isNull())
                window.resize(1400, 900)
                window.show()
                self.app.processEvents()
                self.assertEqual(window.preview_image.size(), QSize(190, 266))
                window.resize(1000, 650)
                self.app.processEvents()
                self.assertEqual(window.preview_image.size(), QSize(190, 266))
                grid.deleteLater()
            finally:
                window.close()
                self.app.processEvents()
