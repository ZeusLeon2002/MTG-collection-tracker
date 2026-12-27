import tempfile
import unittest
import sqlite3
from pathlib import Path

from collection_store import (CollectionStore, export_mtga, export_plain_text, import_collection,
                              parse_import_details, parse_import_line)


class CollectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.store = CollectionStore(self.directory / "collection.db")
        with self.store.connection:
            self.store.connection.executemany(
                """INSERT INTO cards(card_id,name,set_code,collector_number,nonfoil_available,
                   foil_available,price_usd,price_foil_usd,color_identity,rarity)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                [
                    ("a", "Lightning Bolt", "M10", "146", 1, 1, 1.25, 3.0, "R", "common"),
                    ("b", "Lightning Bolt", "M11", "149", 1, 0, 2.0, None, "R", "common"),
                    ("c", "Island", "M10", "235", 1, 0, None, None, "U", "common"),
                ],
            )

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_legacy_schema_is_backed_up_before_additive_migration(self):
        path = self.directory / "legacy.db"
        connection = sqlite3.connect(path)
        connection.execute("""CREATE TABLE cards (
            card_id TEXT PRIMARY KEY, name TEXT NOT NULL, set_code TEXT NOT NULL DEFAULT '',
            set_name TEXT NOT NULL DEFAULT '', collector_number TEXT NOT NULL DEFAULT '',
            rarity TEXT NOT NULL DEFAULT '', nonfoil_available INTEGER NOT NULL DEFAULT 0,
            foil_available INTEGER NOT NULL DEFAULT 0, price_usd REAL, price_foil_usd REAL)""")
        connection.execute("INSERT INTO cards(card_id,name) VALUES ('old','Legacy card')")
        connection.commit()
        connection.close()

        migrated = CollectionStore(path)
        self.assertEqual(migrated.get_card("old")["name"], "Legacy card")
        backups = list(self.directory.glob("legacy.pre-migration-*.db"))
        self.assertEqual(len(backups), 1)
        snapshot = sqlite3.connect(backups[0])
        self.assertNotIn("color_identity", {row[1] for row in snapshot.execute("PRAGMA table_info(cards)")})
        self.assertEqual(snapshot.execute("SELECT name FROM cards WHERE card_id='old'").fetchone()[0], "Legacy card")
        snapshot.close()
        migrated.close()

    def test_older_app_refuses_a_newer_database_schema(self):
        path = self.directory / "future.db"
        store = CollectionStore(path)
        store.connection.execute(f"PRAGMA user_version = {CollectionStore.SCHEMA_VERSION + 1}")
        store.close()
        with self.assertRaisesRegex(RuntimeError, "newer version"):
            CollectionStore(path)

    def test_mtga_variants_and_face_names_resolve_to_catalog_printings(self):
        with self.store.connection:
            self.store.connection.execute(
                "INSERT INTO cards(card_id,name,set_code,collector_number,nonfoil_available) VALUES (?,?,?,?,1)",
                ("double", "Peter Parker // Amazing Spider-Man", "ASPM", "33"),
            )
            self.store.connection.executemany(
                "INSERT INTO cards(card_id,name,set_code,collector_number,nonfoil_available) VALUES (?,?,?,?,1)",
                [("spider-sense", "Spider-Sense", "OM1", "28"),
                 ("chameleon", "Chameleon, Master of Disguise", "OM1", "46")],
            )
        self.assertEqual(parse_import_line("1 Agent of Treachery <borderless> [TLE] (F)", True),
                         (1, "Agent of Treachery", "TLE", ""))
        self.assertEqual(parse_import_details("1 Agent of Treachery <borderless> [TLE] (F)", True),
                         (1, "Agent of Treachery", "TLE", "", "Foil"))
        self.assertEqual(parse_import_line("2 Forest <254> [THB]", True),
                         (2, "Forest", "THB", "254"))
        self.assertEqual(parse_import_line("1 Peter Parker", True), (1, "Peter Parker", "", ""))
        self.assertEqual(parse_import_line("1 Arcane Signet (FRC) 221", True),
                         (1, "Arcane Signet", "FRC", "221"))
        card = self.store.find_import_card("Peter Parker", "ASPM", "33")
        self.assertEqual(card["card_id"], "double")
        self.assertEqual(self.store.find_import_card("Detect Intrusion", "OM1")["card_id"], "spider-sense")
        self.assertEqual(self.store.find_import_card("Surris, Spidersilk Innovator", "OM1")["card_id"], "double")
        self.assertEqual(self.store.find_import_card("Vazin, Two-Faced Trickster", "OM1")["card_id"], "chameleon")

    def test_mtga_square_bracket_format_is_detected_when_importing_collection(self):
        with self.store.connection:
            self.store.connection.execute(
                "INSERT INTO cards(card_id,name,set_code,collector_number,nonfoil_available) VALUES (?,?,?,?,1)",
                ("offer", "An Offer You Can't Refuse", "FDN", "140"),
            )
        added, unmatched, format_name = import_collection(self.store, "1 An Offer You Can't Refuse [FDN]")
        self.assertEqual((added, unmatched, format_name), (1, [], "MTGA"))
        self.assertEqual(self.store.inventory()[0]["card_id"], "offer")

    def test_mtga_foil_marker_is_kept_when_importing_collection(self):
        added, unmatched, format_name = import_collection(self.store, "1 Lightning Bolt (M10) 146 (F)")
        self.assertEqual((added, unmatched, format_name), (1, [], "MTGA"))
        self.assertEqual(self.store.inventory()[0]["finish"], "Foil")

    def test_add_adjust_remove_and_prices(self):
        self.store.add_card("a", "Foil", 2)
        self.store.add_card("a", "Foil", 1)
        row = self.store.inventory()[0]
        self.assertEqual((row["quantity"], row["unit_price"]), (3, 3.0))
        self.store.adjust_card("a", "Foil", -2)
        self.assertEqual(self.store.inventory()[0]["quantity"], 1)
        self.store.adjust_card("a", "Foil", -1)
        self.assertEqual(self.store.inventory(), [])
        with self.assertRaises(ValueError):
            self.store.add_card("b", "Foil", 1)
        with self.assertRaises(ValueError):
            self.store.add_card("a", "Normal", 0)

    def test_correcting_inventory_printing_preserves_quantity_and_deck_assignment(self):
        from deck_service import DeckStore
        self.store.add_card("a", "Normal", 3)
        decks = DeckStore(self.store)
        deck_id = decks.save_deck("Correction", "modern")
        decks.add(deck_id, "a", "Normal", "main", 1)
        quantity = self.store.replace_inventory_printing("a", "Normal", "b")
        self.assertEqual(quantity, 3)
        self.assertEqual([(r["card_id"], r["quantity"]) for r in self.store.inventory()], [("b", 3)])
        deck_card = decks.cards(deck_id)[0]
        self.assertEqual((deck_card["card_id"], deck_card["quantity"], deck_card["proxy"]), ("b", 1, 0))

    def test_exact_printing_and_invalid_lines(self):
        added, unmatched, fmt = import_collection(self.store, "Deck\n2 Lightning Bolt (M11) 149\n1 Lightning Bolt (BAD) 1\n0 Island")
        self.assertEqual((added, fmt), (2, "MTGA"))
        self.assertEqual(len(unmatched), 2)
        self.assertEqual(self.store.inventory()[0]["card_id"], "b")
        self.assertIsNone(parse_import_line("0 Island", False))

    def test_export_and_reimport(self):
        self.store.add_card("a", "Normal", 2)
        self.store.add_card("a", "Foil", 1)
        rows = self.store.inventory()
        arena = self.directory / "arena.txt"
        plain = self.directory / "plain.txt"
        export_mtga(rows, arena)
        export_plain_text(rows, plain)
        self.assertIn("3 Lightning Bolt (M10) 146", arena.read_text())
        self.assertIn("2 Lightning Bolt", plain.read_text())
        self.assertEqual(import_collection(self.store, arena.read_text())[0], 3)
        self.assertEqual(sum(r["quantity"] for r in self.store.inventory()), 6)

    def test_search_filters_and_literal_wildcards(self):
        self.assertEqual(len(self.store.search_cards("Lightning", color="R")), 2)
        self.assertEqual(len(self.store.search_cards("", color="U", rarity="common")), 1)
        self.assertEqual(self.store.search_cards("%"), [])
        self.assertEqual(self.store.search_cards("_"), [])

    def test_search_can_limit_results_to_selected_languages(self):
        with self.store.connection:
            self.store.connection.execute("UPDATE cards SET lang='en' WHERE card_id='a'")
            self.store.connection.execute("UPDATE cards SET lang='es' WHERE card_id='b'")
        self.assertEqual([r["card_id"] for r in self.store.search_cards("Lightning", languages=["es"])], ["b"])
        self.assertEqual(self.store.search_cards("Lightning", languages=[]), [])

    def test_surris_search_alias_returns_independent_printings(self):
        with self.store.connection:
            self.store.connection.executemany(
                "INSERT INTO cards(card_id,name,oracle_id,lang,set_code,collector_number) VALUES (?,?,?,?,?,?)",
                [("peter-en", "Peter Parker // Amazing Spider-Man", "oracle-peter", "en", "SPM", "10"),
                 ("peter-ja", "ピーター・パーカー // アメイジング・スパイダーマン", "oracle-peter", "ja", "SPM", "10")],
            )
        rows = self.store.search_cards("Surris")
        self.assertEqual({row["card_id"] for row in rows}, {"peter-en", "peter-ja"})
        self.assertEqual({row["lang"] for row in rows}, {"en", "ja"})

    def test_catalog_search_paginates_all_printings_without_dropping_rows(self):
        with self.store.connection:
            self.store.connection.executemany(
                "INSERT INTO cards(card_id,name,set_code,collector_number,nonfoil_available) VALUES (?,?,?,?,1)",
                [(f"reprint-{i}", "Pagination Test", "ZZZ", str(i)) for i in range(6)],
            )
        first = self.store.search_cards("Pagination Test", limit=2)
        second = self.store.search_cards("Pagination Test", limit=2, offset=2)
        third = self.store.search_cards("Pagination Test", limit=2, offset=4)
        self.assertEqual([len(first), len(second), len(third)], [2, 2, 2])
        self.assertEqual(len({row["card_id"] for row in first + second + third}), 6)

    def test_sync_preserves_inventory(self):
        self.store.add_card("a", "Normal", 1)
        catalog = self.directory / "catalog.csv"
        catalog.write_text("id,name,display_name,oracle_id,lang,uri,set_name,collector_number,nonfoil,foil,price_usd\n"
                           "a,Lightning Bolt,Rayo de relámpago,oracle-lightning,en,"
                           "https://scryfall.com/card/m10/146/test,Magic,146,True,True,4.5\n", encoding="utf-8")
        self.assertEqual(self.store.sync_catalog(catalog), 1)
        self.assertEqual(self.store.sync_catalog(catalog), 0)
        self.assertEqual(self.store.inventory()[0]["unit_price"], 4.5)
        self.assertEqual(self.store.inventory()[0]["display_name"], "Rayo de relámpago")


if __name__ == "__main__":
    unittest.main()
