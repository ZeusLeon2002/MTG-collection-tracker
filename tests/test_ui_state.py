import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication

from card_viewer import CardViewer
from tracker_gui import TrackerWindow


class UiStateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def settle(self):
        for _ in range(5):
            self.app.processEvents()

    def test_preferences_round_trip_and_alignment(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            window = TrackerWindow(p / "db", p / "catalog", p / "images", startup=False)
            window.show()
            window.tabs.setCurrentIndex(1)
            window.inventory_browser.set_mode(True)
            window.inventory_filters.query.setText("Island")
            window.inventory_filters.finish.setCurrentIndex(2)
            window.inventory_table.setColumnWidth(0, 321)
            window._set_column_visible(window.inventory_table.horizontalHeader(), 2, False)
            window.catalog_filters.edition.setText("ABC")
            window.deck_panel.deck_query.setText("Control")
            self.settle()
            window._align_preview()
            frame = window._left_frame_geometry()
            preview_top = window.preview_frame.mapToGlobal(QPoint()).y()
            self.assertLessEqual(abs(preview_top - frame.top()), 1)
            self.assertLessEqual(abs(preview_top + window.preview_frame.height() - 1 - frame.bottom()), 1)
            window.close()
            self.settle()
            restored = TrackerWindow(p / "db", p / "catalog", p / "images", startup=False)
            try:
                self.assertEqual(restored.tabs.currentIndex(), 1)
                self.assertTrue(restored.inventory_browser.grid_mode)
                self.assertEqual(restored.inventory_browser.stack.currentIndex(), 2)
                self.assertEqual(restored.inventory_filters.query.text(), "Island")
                self.assertEqual(restored.inventory_filters.finish.currentData(), "Foil")
                self.assertEqual(restored.inventory_table.columnWidth(0), 321)
                self.assertTrue(restored.inventory_table.isColumnHidden(2))
                self.assertEqual(restored.catalog_filters.edition.text(), "ABC")
                self.assertEqual(restored.deck_panel.deck_query.text(), "Control")
            finally:
                restored.close()
                self.settle()

    def test_fullscreen_has_no_text(self):
        with tempfile.TemporaryDirectory() as temp, patch("card_viewer.load_preview", return_value=None):
            p = Path(temp)
            window = TrackerWindow(p / "db", p / "catalog", p / "images", startup=False)
            try:
                viewer = CardViewer(window, "test", p)
                viewer.showFullScreen()
                self.settle()
                self.assertEqual(viewer.card.text(), "")
                viewer.reject()
            finally:
                window.close()

    def test_language_switch_is_applied_and_persisted(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            window = TrackerWindow(p / "db", p / "catalog", p / "images", startup=False)
            try:
                window._change_language("en")
                self.assertEqual(window.tabs.tabText(0), "Catalog")
                self.assertEqual(window.catalog_more.text(), "Load more printings")
                self.assertEqual(window.store.get_preference("language", "es"), "en")
                window._change_language("es")
                self.assertEqual(window.tabs.tabText(0), "Catálogo")
                self.assertEqual(window.catalog_more.text(), "Cargar más impresiones")
            finally:
                window.close()
                self.settle()
