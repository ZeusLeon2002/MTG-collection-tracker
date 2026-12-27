import io
import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import MagicMock, patch

from PIL import Image

from image_cache import compact_cache, has_cached_image, store_cached_image
from image_service import load_preview
from main import _download_one_image

CARD_ID = "78fec7e6-5ed9-46dc-93b4-7a054d763403"


def image_bytes(size, color, fmt):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format=fmt)
    return buffer.getvalue()


def response(*, document=None, data=b""):
    result = MagicMock()
    result.__enter__.return_value = result
    result.json.return_value = document
    result.iter_content.return_value = [data]
    return result


class ImageCacheTests(unittest.TestCase):
    def test_progressive_download_uses_grid_then_display(self):
        normal = image_bytes((488, 680), "red", "WEBP")
        large = image_bytes((672, 936), "blue", "WEBP")
        urls = {"grid": "https://cards.scryfall.io/grid/test.webp",
                "display": "https://cards.scryfall.io/display/test.webp"}
        metadata = response(document={"image_uris": urls})
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            with patch(
                "image_service.requests.get",
                side_effect=[metadata, response(data=normal), metadata, response(data=large)],
            ) as get:
                self.assertEqual(load_preview(CARD_ID, folder, Event()), normal)
                self.assertEqual(load_preview(CARD_ID, folder, Event(), size="large"), large)
                self.assertEqual(load_preview(CARD_ID, folder, Event()), large)
                self.assertEqual(get.call_count, 4)
                self.assertEqual(get.call_args_list[1].args[0], urls["grid"])
                self.assertEqual(get.call_args_list[3].args[0], urls["display"])
            self.assertEqual([p.name for p in folder.iterdir()], [f"{CARD_ID}.large.webp"])

    def test_bulk_skips_higher_resolution_and_legacy_thumbnail_upgrades(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / f"{CARD_ID}.jpg").write_bytes(image_bytes((146, 204), "red", "JPEG"))
            self.assertTrue(has_cached_image(folder, CARD_ID))
            normal = image_bytes((488, 680), "blue", "WEBP")
            store_cached_image(folder, CARD_ID, "normal", normal)
            self.assertFalse((folder / f"{CARD_ID}.jpg").exists())
            with patch("main.requests.get") as get:
                self.assertEqual(_download_one_image(CARD_ID, "https://cards.scryfall.io/thumb/a.webp",
                                                     folder, Event()), "skipped")
                get.assert_not_called()

    def test_cancelled_upgrade_does_not_delete_preview(self):
        normal = image_bytes((488, 680), "red", "JPEG")
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            store_cached_image(folder, CARD_ID, "normal", normal)
            cancel = Event()
            cancel.set()
            with patch("image_service.requests.get") as get:
                self.assertIsNone(load_preview(CARD_ID, folder, cancel, size="large"))
                get.assert_not_called()
            self.assertEqual(load_preview(CARD_ID, folder, Event()), normal)

    def test_compaction_preserves_normal_when_large_is_corrupt(self):
        normal = image_bytes((488, 680), "red", "JPEG")
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / f"{CARD_ID}.jpg").write_bytes(normal)
            (folder / f"{CARD_ID}.large.jpg").write_bytes(b"broken")
            compact_cache(folder)
            self.assertEqual((folder / f"{CARD_ID}.jpg").read_bytes(), normal)


if __name__ == "__main__":
    unittest.main()
