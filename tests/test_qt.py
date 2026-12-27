import os
import io
import time
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from PIL import Image
from tracker_gui import TrackerWindow


class QtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_preview_displays_and_clears_on_new_selection(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            window = TrackerWindow(p / "test.db", p / "catalog", p / "images", startup=False)
            try:
                image = io.BytesIO()
                Image.new("RGB", (200, 280), "red").save(image, format="JPEG")
                window.preview_id = 1
                window._show_preview(1, image.getvalue(), None)
                self.assertIsNotNone(window.preview_image.pixmap())
                self.assertFalse(window.preview_image.pixmap().isNull())
                window._queue_preview({"card_id": "next", "name": "Next", "set_code": "SET", "collector_number": "1"})
                window.preview_timer.stop()
                window._scale_preview()
                self.assertIsNone(window._preview_pixmap)
                self.assertEqual(window.preview_image.text(), "Loading image…")
                window._show_preview(1, image.getvalue(), None)
                self.assertEqual(window.preview_image.text(), "Loading image…")
            finally:
                window.close()
                self.app.processEvents()

    def test_selected_card_displays_cached_image(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            cache = p / "images"
            cache.mkdir()
            card_id = "78fec7e6-5ed9-46dc-93b4-7a054d763403"
            Image.new("RGB", (200, 280), "blue").save(cache / f"{card_id}.jpg")
            window = TrackerWindow(p / "test.db", p / "catalog", cache, startup=False)
            try:
                with window.store.connection:
                    window.store.connection.execute(
                        "INSERT INTO cards(card_id,name,set_code,collector_number,nonfoil_available) VALUES (?,?,?,?,1)",
                        (card_id, "Cached card", "SET", "1"),
                    )
                window.show()
                window.query.setText("Cached card")
                window.search_catalog()
                deadline = time.monotonic() + 5
                while window._preview_pixmap is None and time.monotonic() < deadline:
                    QTest.qWait(50)
                self.assertIsNotNone(window._preview_pixmap)
                self.assertFalse(window.preview_image.pixmap().isNull())
            finally:
                window.close()
                self.app.processEvents()

    def test_search_add_adjust_and_tabs(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            window = TrackerWindow(p / "test.db", p / "catalog", p / "images", startup=False)
            try:
                with window.store.connection:
                    window.store.connection.execute(
                        """INSERT INTO cards(card_id,name,set_code,collector_number,nonfoil_available,
                           foil_available,price_usd) VALUES ('a','Island','M10','235',1,0,1.5)"""
                    )
                window.query.setText("Island")
                window.search_catalog()
                self.assertEqual(window.catalog_model.rowCount(), 1)
                window.add_selected()
                self.assertEqual(window.inventory_model.rowCount(), 1)
                window.tabs.setCurrentIndex(1)
                window.inventory_table.selectRow(0)
                window.adjust(1)
                window.adjust(1)
                self.assertEqual(window.store.inventory()[0]["quantity"], 3)
                self.assertIn("$4.50", window.summary.text())
                self.app.processEvents()
            finally:
                window.close()
                self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
