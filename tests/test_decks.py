import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from collection_store import CollectionStore
from deck_service import DeckStore, validate_deck


class DeckTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = CollectionStore(Path(self.temp.name) / "test.db")
        self.decks = DeckStore(self.store)
        with self.store.connection:
            self.store.connection.executemany(
                """INSERT INTO cards(card_id,name,set_code,collector_number,nonfoil_available,foil_available)
                   VALUES (?,?,?,?,?,?)""",
                [("a", "Red Leader", "A", "1", 1, 1),
                 ("b", "Blue Spell", "A", "2", 1, 0),
                 ("c", "Snow Island", "A", "3", 1, 0),
                 ("d", "Blue Spell", "B", "4", 1, 0),
                 ("e", "Second Leader", "A", "5", 1, 0)],
            )
        self.decks.save_rules([
            self.rule("a", "Red Leader", "Legendary Creature — Human", ["R"], text="Partner"),
            self.rule("b", "Blue Spell", "Instant", ["U"], oracle="spell"),
            self.rule("c", "Snow Island", "Basic Snow Land — Island", ["U"]),
            self.rule("d", "Blue Spell", "Instant", ["U"], oracle="spell"),
            self.rule("e", "Second Leader", "Legendary Creature — Human", ["U"], text="Partner"),
        ])

    def test_deck_market_value_uses_the_selected_finish_and_quantity(self):
        deck_id = self.decks.save_deck("Precio", "modern")
        with self.store.connection:
            self.store.connection.execute("UPDATE cards SET price_usd=2.0, price_foil_usd=5.0 WHERE card_id='a'")
        self.store.add_card("a", "Normal", 3)
        self.decks.add(deck_id, "a", "Normal", "main", 3)
        self.decks.add(deck_id, "a", "Foil", "main", 2, proxy=True)
        self.assertEqual(self.decks.total_value(deck_id), 16.0)

    @staticmethod
    def rule(id, name, type_line, colors, text="", oracle=None):
        return {"id": id, "name": name, "oracle_id": oracle or id, "type_line": type_line,
                "oracle_text": text, "color_identity": colors, "keywords": ["Partner"] if text == "Partner" else [],
                "legalities": {k: "legal" for k in ("standard", "modern", "pioneer", "legacy", "vintage",
                                                     "pauper", "historic", "commander", "brawl", "historicbrawl")}}

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_reservations_and_inventory_protection(self):
        one = self.decks.save_deck("One", "modern")
        two = self.decks.save_deck("Two", "modern")
        self.store.add_card("a", "Normal", 2)
        self.store.add_card("a", "Foil", 1)
        self.decks.add(one, "a", "Normal", "main", 1)
        self.decks.add(two, "a", "Normal", "main", 1)
        self.assertEqual(self.decks.available("a", "Normal"), 0)
        with self.assertRaises(ValueError):
            self.decks.add(two, "a", "Normal", "main", 1)
        with self.assertRaises(ValueError):
            self.store.adjust_card("a", "Normal", -1)
        with self.assertRaises(ValueError):
            self.store.remove_card("a", "Normal")
        with self.assertRaises(ValueError):
            self.store.change_finish("a", "Normal", "Foil", 1)
        self.decks.add(two, "a", "Foil", "main", 1)
        self.assertEqual(len(self.decks.usage()[("a", "Normal")]), 2)
        self.decks.delete_deck(one)
        self.assertEqual(self.decks.available("a", "Normal"), 1)

    def test_proxies_reconcile_in_deck_order_and_keep_finish(self):
        one = self.decks.save_deck("One", "commander")
        two = self.decks.save_deck("Two", "commander")
        self.decks.add(one, "a", "Foil", "commander", 1, True)
        self.decks.add(two, "a", "Foil", "main", 2, True)
        self.store.add_card("a", "Normal", 3)
        self.decks.reconcile()
        self.assertTrue(self.decks.cards(one)[0]["proxy"])
        self.store.add_card("a", "Foil", 2)
        self.decks.reconcile()
        self.assertFalse(self.decks.cards(one)[0]["proxy"])
        rows = self.decks.cards(two)
        self.assertEqual(sorted((r["proxy"], r["quantity"]) for r in rows), [(0, 1), (1, 1)])
        self.assertEqual(self.decks.available("a", "Foil"), 0)

    def test_clearing_inventory_keeps_decks_as_proxies(self):
        deck = self.decks.save_deck("Keep me", "modern")
        self.store.add_card("a", "Normal", 2)
        self.decks.add(deck, "a", "Normal", "main", 1)
        self.decks.add(deck, "a", "Normal", "main", 1, proxy=True)
        self.assertEqual(self.decks.clear_inventory(), 2)
        self.assertEqual(self.store.inventory(), [])
        rows = self.decks.cards(deck)
        self.assertEqual([(r["quantity"], r["proxy"]) for r in rows], [(2, 1)])

    def test_replacing_deck_card_uses_available_compatible_printing(self):
        deck = self.decks.save_deck("Replace", "modern")
        self.store.add_card("b", "Normal", 2)
        self.decks.add(deck, "d", "Normal", "main", 1, proxy=True)
        source = self.decks.cards(deck)[0]
        self.decks.replace_card(deck, source, "b", "Normal", 1)
        stored = self.decks.cards(deck)[0]
        self.assertEqual((stored["card_id"], stored["proxy"]), ("b", 0))
        self.assertEqual(self.decks.available("b", "Normal"), 1)

    def test_commander_identity_pairing_and_cross_printing_singleton(self):
        deck = self.decks.save_deck("Command", "commander")
        for id, section, qty in (("a", "commander", 1), ("b", "main", 1),
                                 ("d", "main", 1), ("c", "main", 97)):
            self.decks.add(deck, id, "Normal", section, qty, True)
        errors, warnings = validate_deck("commander", self.decks.cards(deck))
        self.assertTrue(any("color identity" in e for e in errors))
        self.assertTrue(any("maximum 1" in e for e in errors))
        self.assertFalse(any("Snow Island: 97" in e for e in errors))
        self.assertTrue(warnings)
        self.decks.add(deck, "e", "Normal", "commander", 1, True)
        errors, _ = validate_deck("commander", self.decks.cards(deck))
        self.assertFalse(any("color identity" in e for e in errors))
        self.assertFalse(any("combinación" in e for e in errors))

    def test_commander_requires_eligibility_and_known_pairing_rules(self):
        deck = self.decks.save_deck("Eligibility", "commander")
        self.decks.add(deck, "b", "Normal", "commander", 1, True)
        errors, _ = validate_deck("commander", self.decks.cards(deck))
        self.assertTrue(any("card type requirements" in error for error in errors))

        self.decks.add(deck, "a", "Normal", "commander", 1, True)
        errors, _ = validate_deck("commander", self.decks.cards(deck))
        self.assertTrue(any("valid commander pair" in error for error in errors))

        with self.store.connection:
            self.store.connection.execute("DELETE FROM card_rules WHERE card_id='b'")
        errors, _ = validate_deck("commander", self.decks.cards(deck))
        self.assertTrue(any("rules data is missing" in error for error in errors))

    def test_deck_import_matches_a_face_name_and_mtga_printing_hint(self):
        with self.store.connection:
            self.store.connection.execute(
                "INSERT INTO cards(card_id,name,set_code,collector_number,nonfoil_available) VALUES (?,?,?,?,1)",
                ("double", "Peter Parker // Amazing Spider-Man", "ASPM", "33"),
            )
        plan, missing, unknown = self.decks.plan_import([
            {"name": "Peter Parker", "set_code": "ASPM", "collector_number": "33", "quantity": 1}
        ], flexible=True)
        self.assertFalse(plan)
        self.assertEqual(missing[0][0], "double")
        self.assertFalse(unknown)

        with self.store.connection:
            self.store.connection.execute("UPDATE cards SET foil_available=1 WHERE card_id='double'")
        plan, missing, unknown = self.decks.plan_import([
            {"name": "Peter Parker", "set_code": "ASPM", "collector_number": "33",
             "quantity": 1, "finish": "Foil"}
        ], flexible=True)
        self.assertFalse(plan)
        self.assertEqual(missing[0][1], "Foil")
        self.assertFalse(unknown)

        with self.store.connection:
            self.store.connection.execute(
                "INSERT INTO cards(card_id,name,set_code,collector_number,foil_available) VALUES (?,?,?,?,1)",
                ("doublefoil", "Peter Parker // Amazing Spider-Man", "SPM", "10"),
            )
            self.store.connection.execute("UPDATE cards SET foil_available=0 WHERE card_id='double'")
        plan, missing, unknown = self.decks.plan_import([
            {"name": "Peter Parker", "set_code": "ASPM", "collector_number": "33",
             "quantity": 1, "finish": "Foil"}
        ], flexible=True)
        self.assertFalse(plan)
        self.assertEqual(missing[0][0], "doublefoil")
        self.assertFalse(unknown)

    def test_import_can_choose_a_compatible_reprint_owned_in_inventory(self):
        self.store.add_card("b", "Normal", 1)
        self.store.add_card("d", "Normal", 2)
        options = self.decks.compatible_inventory([
            {"name": "Blue Spell", "set_code": "UNKNOWN", "quantity": 1}
        ])
        self.assertEqual([option["card_id"] for option in options[0]], ["b", "d"])
        plan, missing, unknown = self.decks.plan_import(
            [{"name": "Blue Spell", "set_code": "UNKNOWN", "quantity": 3}], flexible=True,
            preferred_printings={0: ("b", "Normal")},
        )
        self.assertEqual([(row[0], row[3]) for row in plan], [("b", 1), ("d", 2)])
        self.assertFalse(missing)
        self.assertFalse(unknown)

    def test_import_compatibility_uses_owned_rows_without_scanning_the_full_catalog(self):
        self.store.add_card("b", "Normal", 1)
        entries = [{"name": "Blue Spell", "quantity": 1}]
        with patch.object(self.store, "find_import_cards", side_effect=AssertionError("full catalog scan")):
            options = self.decks.compatible_inventory(entries)
            self.assertIn(0, options)
            plan, missing, unknown = self.decks.plan_import(
                entries, flexible=True, preferred_printings={0: ("b", "Normal")},
                compatible_options=options,
            )
        self.assertEqual(plan, [("b", "Normal", "main", 1, False)])
        self.assertFalse(missing)
        self.assertFalse(unknown)

    def test_pasted_deck_parser_reads_common_sections_and_printing_syntaxes(self):
        from deck_ui import parse_deck_text
        entries, ignored = parse_deck_text(
            "// Commander\n1x Peter Parker (OM1) 21\n\nDeck\n4 Forest\n"
            "Sideboard\n2 Opt [M21] #59 [Cantrip]\n"
        )
        self.assertFalse(ignored)
        self.assertEqual([(e["name"], e["quantity"], e["section"]) for e in entries], [
            ("Peter Parker", 1, "commander"), ("Forest", 4, "main"), ("Opt", 2, "sideboard")
        ])
        self.assertEqual((entries[0]["set_code"], entries[0]["collector_number"]), ("OM1", "21"))
        self.assertEqual((entries[2]["set_code"], entries[2]["collector_number"]), ("M21", "59"))

    def test_banned_restricted_and_copy_exception(self):
        deck = self.decks.save_deck("Vintage", "vintage")
        rule = self.rule("b", "Blue Spell", "Instant", ["U"], text="A deck can have any number of cards named Blue Spell.")
        rule["legalities"]["vintage"] = "restricted"
        self.decks.save_rules([rule])
        self.decks.add(deck, "b", "Normal", "main", 2, True)
        errors, _ = validate_deck("vintage", self.decks.cards(deck))
        self.assertTrue(any("maximum 1" in e for e in errors))
        rule["legalities"]["modern"] = "banned"
        self.decks.save_rules([rule])
        errors, _ = validate_deck("modern", self.decks.cards(deck))
        self.assertTrue(any("banned" in e for e in errors))
        self.assertFalse(any("maximum" in e for e in errors))

    def test_missing_rules_and_sideboard(self):
        deck = self.decks.save_deck("Test", "commander")
        self.decks.add(deck, "b", "Normal", "sideboard", 16, True)
        with self.store.connection:
            self.store.connection.execute("DELETE FROM card_rules WHERE card_id='b'")
        errors, warnings = validate_deck("commander", self.decks.cards(deck))
        self.assertTrue(any("Sideboard" in e for e in errors))
        self.assertTrue(any("Missing rules data" in w for w in warnings))

    def test_import_allocates_only_free_copies_and_preserves_explicit_printing(self):
        deck = self.decks.save_deck("Existing", "modern")
        self.store.add_card("b", "Normal", 1)
        self.store.add_card("d", "Normal", 2)
        self.decks.add(deck, "b", "Normal", "main", 1)
        plan, missing, unknown = self.decks.plan_import([
            {"name": "Blue Spell", "quantity": 3, "section": "main"},
            {"name": "Blue Spell", "set_code": "A", "collector_number": "2", "quantity": 1},
            {"name": "Unknown", "quantity": 1},
        ], flexible=True)
        self.assertEqual(plan, [("d", "Normal", "main", 2, False)])
        self.assertEqual(sum(row[3] for row in missing), 2)
        self.assertEqual(unknown, ["Unknown"])
        plan, missing, _ = self.decks.plan_import([
            {"card_id": "d", "finish": "Normal", "quantity": 3}
        ])
        self.assertEqual(plan, [("d", "Normal", "main", 2, False)])
        self.assertEqual(missing, [("d", "Normal", "main", 1, True)])


class DeckQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_deck_detail_and_grid_modes(self):
        from tracker_gui import TrackerWindow
        with tempfile.TemporaryDirectory() as temp, patch("deck_ui.fetch_rules", return_value=[]):
            p = Path(temp)
            window = TrackerWindow(p / "db", p / "catalog", p / "images", startup=False)
            try:
                with window.store.connection:
                    window.store.connection.execute(
                        "INSERT INTO cards(card_id,name,set_code,collector_number,nonfoil_available) VALUES ('a','Test','A','1',1)")
                deck = window.deck_store.save_deck("Example", "commander")
                window.deck_store.add(deck, "a", "Normal", "commander", 1, True)
                window.tabs.setCurrentIndex(2)
                panel = window.deck_panel
                panel._overview_mode(True)
                self.assertEqual(panel.deck_grid.count(), 1)
                panel.open_deck(deck)
                self.assertIn("Example", panel.title.text())
                self.assertIn("Validation", panel.analysis.toPlainText())
                panel._detail_mode(True)
                self.assertEqual(panel.card_grid.count(), 1)
                panel.back()
                window.tabs.setCurrentIndex(0)
                window.query.setText("Test")
                window.search_catalog()
                self.assertEqual(window.catalog_model.rowCount(), 1)
                self.assertIn("Example", window.catalog_model.rows[0]["deck_usage"])
            finally:
                window.close()
                self.app.processEvents()

    def test_native_export_import_respects_reservations(self):
        import json
        from PySide6.QtWidgets import QDialog, QMessageBox
        from tracker_gui import TrackerWindow
        with tempfile.TemporaryDirectory() as temp, patch("deck_ui.DeckPanel.fetch"):
            p = Path(temp)
            window = TrackerWindow(p / "db", p / "catalog", p / "images", startup=False)
            try:
                with window.store.connection:
                    window.store.connection.execute(
                        "INSERT INTO cards(card_id,name,set_code,collector_number,nonfoil_available,foil_available) "
                        "VALUES ('a','Test','A','1',1,1)")
                window.store.add_card("a", "Foil", 1)
                deck = window.deck_store.save_deck("Original", "commander", "Notes")
                window.deck_store.add(deck, "a", "Foil", "commander", 1)
                panel = window.deck_panel
                panel.open_deck(deck)
                path = p / "test.mtgdeck.json"
                def save_export(dialog):
                    dialog.radios[1].setChecked(True)
                    with patch("exchange_dialogs.QFileDialog.getSaveFileName",
                               return_value=(str(path), "Mazo de la app")):
                        dialog._save()
                    return QDialog.DialogCode.Accepted
                with patch("deck_ui.ExportPreviewDialog.exec", new=save_export):
                    panel.export_deck()
                data = json.loads(path.read_text())
                self.assertEqual(data["cards"][0]["finish"], "Foil")
                with patch("deck_ui.DeckDetailsDialog.exec", return_value=QDialog.DialogCode.Accepted), \
                     patch("deck_ui.DeckDetailsDialog.values", return_value=("Copy", "commander", "Notes")), \
                     patch("deck_ui.show_question", return_value=QMessageBox.StandardButton.Yes):
                    panel.import_deck_source(path.read_text())
                cards = window.deck_store.cards(panel.current_id)
                self.assertEqual((cards[0]["finish"], cards[0]["proxy"]), ("Foil", 1))
                self.assertEqual(window.deck_store.available("a", "Foil"), 0)
            finally:
                window.close()
                self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
