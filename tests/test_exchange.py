import json
import tempfile
import unittest
from pathlib import Path

from collection_exchange import export_collection, import_collection_file
from collection_store import CollectionStore


class ExchangeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name)
        self.store = CollectionStore(self.folder / "source.db")
        with self.store.connection:
            self.store.connection.executemany(
                """INSERT INTO cards(card_id,name,set_code,collector_number,rarity,color_identity,
                   nonfoil_available,foil_available) VALUES (?,?,?,?,?,?,?,?)""",
                [("a", "Bolt", "M10", "146", "common", "R", 1, 1),
                 ("b", "Bolt", "M11", "149", "common", "R", 1, 0)],
            )

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_change_finish_only_selected_printing_and_quantity(self):
        self.store.add_card("a", "Normal", 5)
        self.store.add_card("a", "Foil", 2)
        self.store.add_card("b", "Normal", 4)
        self.store.change_finish("a", "Normal", "Foil", 1)
        quantities = {(r["card_id"], r["finish"]): r["quantity"] for r in self.store.inventory()}
        self.assertEqual(quantities, {("a", "Normal"): 4, ("a", "Foil"): 3, ("b", "Normal"): 4})
        with self.assertRaises(ValueError):
            self.store.change_finish("b", "Normal", "Foil", 1)
        with self.assertRaises(ValueError):
            self.store.change_finish("a", "Normal", "Foil", 10)
        self.assertEqual(sum(r["quantity"] for r in self.store.inventory()), 11)

    def test_round_trip_preserves_printing_and_finish(self):
        self.store.add_card("a", "Normal", 2)
        self.store.add_card("a", "Foil", 3)
        self.store.add_card("b", "Normal", 1)
        path = self.folder / "collection.mtgcollection.json"
        export_collection(self.store, path)
        for row in self.store.inventory():
            self.store.remove_card(row["card_id"], row["finish"])
        added, skipped = import_collection_file(self.store, path)
        self.assertEqual((added, skipped), (6, []))
        self.assertEqual({(r["card_id"], r["finish"]): r["quantity"] for r in self.store.inventory()},
                         {("a", "Normal"): 2, ("a", "Foil"): 3, ("b", "Normal"): 1})

    def test_invalid_file_and_unknown_printings(self):
        path = self.folder / "bad.json"
        path.write_text('{"format":"other","version":1,"cards":[]}')
        with self.assertRaises(ValueError):
            import_collection_file(self.store, path)
        path.write_text(json.dumps({"format": "mtg-collection-tracker", "version": 1, "cards": [
            {"card_id": "missing", "finish": "Normal", "quantity": 1},
            {"card_id": "a", "finish": "Foil", "quantity": False},
            {"card_id": "b", "finish": "Foil", "quantity": 1},
        ]}))
        added, skipped = import_collection_file(self.store, path)
        self.assertEqual((added, len(skipped)), (0, 3))
        self.assertEqual(self.store.inventory(), [])


if __name__ == "__main__":
    unittest.main()
