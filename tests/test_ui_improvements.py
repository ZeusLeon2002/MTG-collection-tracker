import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PIL import Image
from PySide6.QtWidgets import QApplication

from card_filters import LanguageFilterButton, matches_card
from collection_store import CollectionStore
from deck_service import DeckStore
from deck_ui import AddDeckCardsDialog
from tracker_gui import TrackerWindow


class ImprovementsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name)
        self.store = CollectionStore(self.path / "db")
        with self.store.connection:
            self.store.connection.executemany(
                """INSERT INTO cards(card_id,name,set_code,set_name,collector_number,rarity,color_identity,
                   nonfoil_available,foil_available) VALUES (?,?,?,?,?,?,?,?,?)""",
                [("a", "Alpha", "AAA", "Alpha Set", "1", "rare", "R", 1, 1),
                 ("b", "Beta", "BBB", "Beta Set", "2", "common", "U", 1, 0)],
            )
        self.decks = DeckStore(self.store)
        self.store.add_card("a", "Foil", 3)
        self.store.add_card("b", "Normal", 2)
        self.one = self.decks.save_deck("One", "commander")
        self.two = self.decks.save_deck("Two", "commander")
        self.decks.add(self.one, "a", "Foil", "main", 2)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_transfer_and_split_commander(self):
        source = self.decks.placements("a", "Foil", self.two)[0]
        self.decks.transfer(self.decks.key(source), self.two, "main", 1)
        self.assertEqual(self.decks.available("a", "Foil"), 1)
        self.assertEqual(self.decks.cards(self.one)[0]["quantity"], 1)
        self.decks.add(self.two, "a", "Foil", "main", 1)
        self.decks.move(self.decks.cards(self.two)[0], "commander", 1)
        self.assertEqual(sorted((r["section"], r["quantity"]) for r in self.decks.cards(self.two)),
                         [("commander", 1), ("main", 1)])
        with self.assertRaises(ValueError):
            self.decks.transfer(self.decks.key(source), self.two, "main", 2)

    def test_catalog_and_shared_filters(self):
        self.assertEqual([r["card_id"] for r in self.store.search_cards("", finish="Foil", usage="assigned")], ["a"])
        self.assertEqual([r["card_id"] for r in self.store.search_cards("", edition="Beta", usage="free")], ["b"])
        filters = dict(query="alpha", color="R", rarity="rare", edition="AAA", finish="Foil", usage="assigned")
        self.assertTrue(matches_card(dict(self.decks.cards(self.one)[0], in_deck=True), filters))
        self.assertFalse(matches_card(dict(self.decks.cards(self.one)[0], in_deck=True), dict(filters, color="U")))

    def test_language_filter_selects_multiple_languages(self):
        button = LanguageFilterButton()
        button.set_available_languages(["en", "es", "ja"])
        self.assertIsNone(button.selected_languages())
        button.set_selected_languages({"en"})
        button.actions_by_code["es"].trigger()
        self.assertEqual(button.selected_languages(), ["en", "es"])
        button.actions_by_code["en"].trigger()
        self.assertEqual(button.selected_languages(), ["es"])

    def test_inventory_first_and_catalog_toggle(self):
        dialog = AddDeckCardsDialog(None, self.decks)
        try:
            self.assertEqual(dialog.results.topLevelItemCount(), 2)
            first = dialog.results.topLevelItem(0)
            assert first is not None
            self.assertIn("Beta", first.text(0))
            dialog.query.setText("Alpha")
            dialog.catalog_button.setChecked(True)
            self.assertEqual(dialog.results.topLevelItemCount(), 1)
            first = dialog.results.topLevelItem(0)
            assert first is not None
            self.assertIn("Alpha", first.text(0))
        finally:
            dialog.close()

    def test_grid_renders_and_filters_with_preview_details(self):
        card_id = "00000000-0000-0000-0000-000000000001"
        images = self.path / "images"
        images.mkdir()
        Image.new("RGB", (200, 280), "red").save(images / f"{card_id}.jpg")
        window = TrackerWindow(self.path / "ui-db", self.path / "catalog", images, startup=False)
        try:
            with window.store.connection:
                window.store.connection.execute(
                    "INSERT INTO cards(card_id,name,set_code,collector_number,rarity,nonfoil_available,foil_available) "
                    "VALUES (?,'Foil Test','SET','1','rare',1,1)", (card_id,))
            window.store.add_card(card_id, "Foil", 3)
            window.refresh_inventory()
            window.tabs.setCurrentIndex(1)
            window.inventory_browser.set_mode(True)
            window.show()
            deadline = time.monotonic() + 4
            while not window.inventory_browser.grid.requested and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(.03)
            self.assertIn(card_id, window.inventory_browser.grid.requested)
            window.inventory_browser.grid.setCurrentRow(0)
            self.assertIn("3 Foil", window.caption.text())
            window.inventory_filters.finish.setCurrentIndex(1)
            self.assertEqual(window.inventory_browser.grid.count(), 0)
            window.inventory_filters.finish.setCurrentIndex(2)
            self.assertEqual(window.inventory_browser.grid.count(), 1)
            window.grab()
            window._align_preview()
            frame = window._left_frame_geometry()
            from PySide6.QtCore import QPoint
            self.assertLessEqual(abs(window.preview_frame.mapToGlobal(QPoint(0, 0)).y()
                                     - frame.top()), 1)
        finally:
            window.close()
            self.app.processEvents()
