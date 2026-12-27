import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from card import Card
from main import catalog_files, update_catalog, write_cards_csv


class CatalogTests(unittest.TestCase):
    def test_atomic_write_keeps_previous_file_on_failure(self):
        class BrokenCard(Card):
            def __init__(self):
                pass

            def get_csv_header(self):
                return "name\n"

            def to_csv_row(self):
                return ["first"]

        def cards():
            yield BrokenCard()
            raise RuntimeError("interrupted")

        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            target = folder / "mtg_card_data_all_2026-01-01_00-00-00.csv"
            target.write_text("previous", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                write_cards_csv(cards(), "2026-01-01_00-00-00", folder)
            self.assertEqual(target.read_text(), "previous")
            self.assertEqual(list(folder.iterdir()), [target])

    def test_up_to_date_catalog_does_not_download(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            target = folder / "mtg_card_data_all_2026-01-01_00-00-00.csv"
            target.write_text("name,display_name,flavor_name\n")
            with patch("main.get_bulk_metadata", return_value={"updated_at": "2026-01-01T00:00:00Z"}), \
                    patch("main.iter_default_cards") as download:
                self.assertEqual(update_catalog(output_dir=folder), (target, 0, False))
                download.assert_not_called()

    def test_catalog_without_digital_name_field_is_refreshed(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            target = folder / "mtg_card_data_all_2026-01-01_00-00-00.csv"
            target.write_text("name,display_name\n")
            with patch("main.get_bulk_metadata", return_value={"updated_at": "2026-01-01T00:00:00Z"}), \
                    patch("main.iter_default_cards", return_value=iter(())) as download, \
                    patch("main.write_cards_csv", return_value=(target, 0)):
                self.assertEqual(update_catalog(output_dir=folder), (target, 0, True))
                download.assert_called_once()

    def test_complete_catalog_is_preferred_to_legacy_default_catalog(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            legacy = folder / "mtg_card_data_2026-01-01_00-00-00.csv"
            complete = folder / "mtg_card_data_all_2025-01-01_00-00-00.csv"
            legacy.touch()
            complete.touch()
            self.assertEqual(catalog_files(folder), [complete])

    def test_optional_artist_and_prices(self):
        card = Card({"name": "Test", "rarity": "common", "id": "id", "scryfall_uri": "uri",
                     "lang": "en", "type_line": "Creature", "foil": True, "nonfoil": True,
                     "set_name": "Set", "collector_number": "1", "booster": True})
        self.assertEqual(card.artist, "")
        self.assertIsNone(card.price_usd)

    def test_display_name_uses_printed_name_and_surris_alias_fallback(self):
        base = {"name": "Peter Parker // Amazing Spider-Man", "rarity": "mythic", "id": "id",
                "scryfall_uri": "https://scryfall.com/card/om1/21", "lang": "en",
                "type_line": "Legendary Creature", "foil": True, "nonfoil": True,
                "set_name": "Through the Omenpaths", "collector_number": "21", "booster": True}
        card = Card({**base, "set": "om1"})
        self.assertEqual(card.display_name, "Surris, Spidersilk Innovator // Surris, Silk-Tech Vanguard")
        self.assertEqual(card.name, "Peter Parker // Amazing Spider-Man")
        printed = Card({**base, "printed_name": "Piter Parker // Amazing Spider-Man"})
        self.assertEqual(printed.display_name, "Piter Parker // Amazing Spider-Man")
        digital = Card({**base, "flavor_name": "Surris, Spidersilk Innovator // Surris, Silk-Tech Vanguard"})
        self.assertEqual(digital.display_name, "Surris, Spidersilk Innovator // Surris, Silk-Tech Vanguard")
        double_face = Card({**base, "card_faces": [
            {"name": "Peter Parker", "flavor_name": "Surris, Spidersilk Innovator"},
            {"name": "Amazing Spider-Man", "flavor_name": "Surris, Silk-Tech Vanguard"},
        ]})
        self.assertEqual(double_face.display_name, "Surris, Spidersilk Innovator // Surris, Silk-Tech Vanguard")


if __name__ == "__main__":
    unittest.main()
