import gzip
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMessageBox

from collection_store import CollectionStore
from download_progress import ProgressResponse, activity, current_activity
from download_widget import DownloadIndicator
from image_estimate import estimate_images
from tracker_gui import TrackerWindow

CARD_ID = "78fec7e6-5ed9-46dc-93b4-7a054d763403"
OTHER_ID = "a3f9de19-705b-4baf-a0e5-02f595158f26"


class DownloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_estimate_excludes_cached_and_uses_sample(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            store = CollectionStore(p / "db")
            with store.connection:
                store.connection.executemany("INSERT INTO cards(card_id,name) VALUES (?,?)",
                                             [(CARD_ID, "A"), (OTHER_ID, "B")])
            store.close()
            images = p / "images"
            images.mkdir()
            (images / f"{CARD_ID}.small.webp").write_bytes(b"x" * 1234)
            result = estimate_images(p / "db", images)
            self.assertEqual(result, {"total": 2, "cached": 1, "missing": 1, "bytes": 1234})

    def test_estimate_can_be_scoped_to_selected_languages(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            store = CollectionStore(p / "db")
            with store.connection:
                store.connection.executemany(
                    "INSERT INTO cards(card_id,name,lang) VALUES (?,?,?)",
                    [(CARD_ID, "A", "en"), (OTHER_ID, "B", "es")],
                )
            store.close()
            result = estimate_images(p / "db", p / "images", {"en"})
            self.assertEqual(result["total"], 1)
            self.assertEqual(result["missing"], 1)

    def test_stream_and_batch_progress(self):
        class Response:
            raw = io.BytesIO(gzip.compress(b"hello" * 50))
            def iter_content(self, size):
                yield b"abc"
        with activity("Batch", 10, "cards", priority=10) as batch:
            batch.update(2, detail="2 new")
            with activity("Stream") as item:
                response = ProgressResponse(Response(), item)
                self.assertEqual(gzip.GzipFile(fileobj=response.raw).read(), b"hello" * 50)
                self.assertGreater(item.done, 0)
                self.assertEqual(list(response.iter_content(3)), [b"abc"])
                state = current_activity()
                assert state is not None
                self.assertEqual(state[0], "Batch")
            widget = DownloadIndicator()
            widget.refresh()
            self.assertIn("2 / 10 cards", widget.label.text())
            self.assertEqual(widget.bar.value(), 200)
            widget.deleteLater()
        self.assertIsNone(current_activity())

    def test_scanner_explains_estimate_and_opens(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            window = TrackerWindow(p / "db", p / "catalog", p / "images", startup=False)
            seen = []
            def dismiss(dialog):
                seen.append((dialog.text(), [b.text() for b in dialog.buttons()]))
                return 0
            try:
                with patch.object(QMessageBox, "exec", dismiss), patch.object(window, "_show_scanner") as scanner:
                    window._show_image_choice({"total": 100000, "cached": 0, "missing": 100000,
                                               "bytes": 2_000_000_000}, scanner=True)
                    scanner.assert_called_once()
                self.assertIn("2.00 GB", seen[0][0])
                self.assertIn("Download and open", seen[0][1])
                self.assertIn("Open without downloading", seen[0][1])
                self.assertIn("Choose languages…", seen[0][1])
            finally:
                window.close()

    def test_completed_download_does_not_prompt_scanner_again(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            window = TrackerWindow(p / "db", p / "catalog", p / "images", startup=False)
            try:
                window.store.set_preference("images_complete_catalog", "catalog-v1")
                with patch.object(window, "_image_download_signature", return_value="catalog-v1"), \
                     patch.object(window, "_show_scanner") as scanner, \
                     patch.object(window, "_request_image_estimate") as estimate:
                    window.open_scanner()
                    scanner.assert_called_once()
                    estimate.assert_not_called()
                with patch.object(window, "_image_download_signature", return_value="catalog-v2"), \
                     patch.object(window, "_request_image_estimate") as estimate:
                    window.open_scanner()
                    estimate.assert_called_once_with("scanner_estimate")
            finally:
                window.close()

    def test_selected_image_languages_are_persisted_and_part_of_signature(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            window = TrackerWindow(p / "db", p / "catalog", p / "images", startup=False)
            try:
                with window.store.connection:
                    window.store.connection.executemany(
                        "INSERT INTO cards(card_id,name,lang) VALUES (?,?,?)",
                        [(CARD_ID, "A", "en"), (OTHER_ID, "B", "es")],
                    )
                window.store.set_preference("image_download_languages", "es,en")
                self.assertEqual(window._selected_image_languages(), {"en", "es"})
                with patch.object(window, "_catalog_signature", return_value="catalog-v3"):
                    self.assertEqual(window._image_download_signature(), "catalog-v3|languages=en,es")
            finally:
                window.close()

    def test_no_missing_images_opens_without_prompt(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            window = TrackerWindow(p / "db", p / "catalog", p / "images", startup=False)
            try:
                with patch.object(window, "_show_scanner") as scanner, \
                     patch.object(window, "_show_image_choice") as choice:
                    window._task_finished("scanner_estimate", {"total": 10, "missing": 0}, None)
                    scanner.assert_called_once()
                    choice.assert_not_called()
            finally:
                window.close()
