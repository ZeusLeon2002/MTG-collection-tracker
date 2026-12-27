import os
import io
import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PIL import Image
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from card_viewer import CardViewer, PreviewLabel
from image_service import load_preview
from image_cache import has_cached_image, store_cached_image
from tracker_gui import TrackerWindow

CARD_ID = "78fec7e6-5ed9-46dc-93b4-7a054d763403"


class ViewerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_large_replaces_normal_and_is_reused_for_preview(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            normal = io.BytesIO()
            large = io.BytesIO()
            Image.new("RGB", (488, 680), "red").save(normal, format="JPEG")
            Image.new("RGB", (672, 936), "blue").save(large, format="WEBP")
            store_cached_image(folder, CARD_ID, "normal", normal.getvalue())
            self.assertTrue((folder / f"{CARD_ID}.jpg").exists())
            store_cached_image(folder, CARD_ID, "large", large.getvalue())
            self.assertFalse((folder / f"{CARD_ID}.jpg").exists())
            self.assertTrue((folder / f"{CARD_ID}.large.webp").exists())
            with patch("image_service.requests.get") as request:
                self.assertEqual(load_preview(CARD_ID, folder, Event()), large.getvalue())
                self.assertEqual(load_preview(CARD_ID, folder, Event(), size="large"), large.getvalue())
                request.assert_not_called()
            self.assertTrue(has_cached_image(folder, CARD_ID))

    def test_failed_upgrade_preserves_normal(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            normal = io.BytesIO()
            Image.new("RGB", (488, 680), "red").save(normal, format="JPEG")
            store_cached_image(folder, CARD_ID, "normal", normal.getvalue())
            with self.assertRaises(OSError):
                store_cached_image(folder, CARD_ID, "large", b"invalid image")
            self.assertEqual(load_preview(CARD_ID, folder, Event()), normal.getvalue())

    def test_legacy_large_removes_duplicate_normal(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            Image.new("RGB", (488, 680), "red").save(folder / f"{CARD_ID}.jpg")
            Image.new("RGB", (672, 936), "blue").save(folder / f"{CARD_ID}.large.jpg")
            self.assertIsNotNone(load_preview(CARD_ID, folder, Event()))
            self.assertFalse((folder / f"{CARD_ID}.jpg").exists())
            self.assertTrue((folder / f"{CARD_ID}.large.jpg").exists())

    def test_viewer_escape_and_theme_persistence(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            window = TrackerWindow(p / "db", p / "catalog", p / "images", startup=False)
            window.theme_action.setChecked(True)
            self.assertEqual(window.store.get_preference("theme", "dark"), "light")
            window.theme_action.setChecked(False)
            with patch("card_viewer.load_preview", return_value=None):
                viewer = CardViewer(window, CARD_ID, p)
                viewer.showFullScreen()
                self.app.processEvents()
                QTest.keyClick(viewer, Qt.Key.Key_Escape)
                self.app.processEvents()
                self.assertTrue(viewer.cancel.is_set())
            window.close()

    def test_foil_overlay_is_painted_on_sidebar_preview(self):
        label = PreviewLabel()
        label.resize(190, 266)
        image = QPixmap(190, 266)
        image.fill(Qt.GlobalColor.red)
        label.setPixmap(image)
        label.set_foil(True)
        label.show()
        self.app.processEvents()
        rendered = QPixmap(label.size())
        label.render(rendered)
        self.assertNotEqual(rendered.toImage().pixelColor(95, 133), image.toImage().pixelColor(95, 133))
        label.set_foil(False)
        label.close()

    def test_card_click_keeps_viewer_open_and_backdrop_closes(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            window = TrackerWindow(p / "db", p / "catalog", p / "images", startup=False)
            preview = QPixmap(100, 140)
            preview.fill(Qt.GlobalColor.red)
            with patch("card_viewer.load_preview", return_value=None):
                viewer = CardViewer(window, CARD_ID, p, preview)
                viewer.showFullScreen()
                self.app.processEvents()
                QTest.mouseClick(viewer.card, Qt.MouseButton.LeftButton)
                self.assertTrue(viewer.isVisible())
                QTest.mouseClick(viewer, Qt.MouseButton.LeftButton, pos=QPoint(5, 5))
                self.assertTrue(viewer.cancel.is_set())
            window.close()

    def test_double_faced_viewer_can_flip_to_second_face(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            window = TrackerWindow(p / "db", p / "catalog", p / "images", startup=False)
            back = io.BytesIO()
            Image.new("RGB", (672, 936), "blue").save(back, format="JPEG")
            with patch("card_viewer.load_preview", return_value=None), \
                    patch("card_viewer.load_second_face", return_value=None):
                viewer = CardViewer(window, CARD_ID, p, double_faced=True)
                viewer.resize(640, 480)
                viewer._back_loaded(back.getvalue(), None)
                self.assertFalse(viewer.flip_button.isHidden())
                self.assertLessEqual(viewer.card.pixmap().height(), viewer.height() - 160)
                viewer._toggle_face()
                self.assertTrue(viewer.showing_back)
                viewer._toggle_face()
                self.assertFalse(viewer.showing_back)
                viewer.close()
            window.close()


if __name__ == "__main__":
    unittest.main()
