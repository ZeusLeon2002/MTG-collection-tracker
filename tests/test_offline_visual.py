import io
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests
from PIL import Image

import network_status
from image_cache import store_cached_image
from image_service import load_preview
from scanner_match import CatalogMatcher
from scanner_vision import cv2, np
from visual_index import VisualIndexReader, build_index, index_path
from collection_store import CollectionStore

CARD_ID = "78fec7e6-5ed9-46dc-93b4-7a054d763403"
OTHER_ID = "a3f9de19-705b-4baf-a0e5-02f595158f26"


class NetworkTests(unittest.TestCase):
    def setUp(self):
        network_status._mark_reachable()

    def tearDown(self):
        network_status._mark_reachable()

    def test_failure_cooldown_and_manual_retry(self):
        request = MagicMock(side_effect=requests.ConnectionError("offline"))
        with self.assertRaises(network_status.NetworkUnavailable):
            with network_status.tracked_request(request, "url"):
                pass
        self.assertTrue(network_status.network_failed())
        with self.assertRaises(network_status.NetworkUnavailable):
            with network_status.tracked_request(request, "url"):
                pass
        self.assertEqual(request.call_count, 1)
        response = request.return_value
        response.__enter__.return_value = response
        response.__exit__.return_value = False
        request.side_effect = None
        with network_status.tracked_request(request, "url", force=True):
            pass
        self.assertFalse(network_status.network_failed())

    def test_cached_image_works_without_network(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            data = io.BytesIO()
            Image.new("RGB", (146, 204), "red").save(data, format="JPEG")
            store_cached_image(folder, CARD_ID, "small", data.getvalue())
            network_status._mark_failed()
            with patch("image_service.requests.get") as request:
                self.assertEqual(load_preview(CARD_ID, folder, threading.Event(), "small"), data.getvalue())
                with self.assertRaises(network_status.NetworkUnavailable):
                    load_preview(OTHER_ID, folder, threading.Event())
                request.assert_not_called()


@unittest.skipIf(cv2 is None or np is None, "OpenCV no disponible")
class VisualIndexTests(unittest.TestCase):
    def test_incremental_index_and_geometric_match(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            images = folder / "images"
            images.mkdir()
            # Textured artwork provides stable feature points for geometric verification.
            rng = np.random.default_rng(42)
            card = rng.integers(0, 256, (440, 315, 3), dtype=np.uint8)
            ok, data = cv2.imencode(".jpg", card)
            self.assertTrue(ok)
            (images / f"{CARD_ID}.small.jpg").write_bytes(data.tobytes())
            cancel = threading.Event()
            def progress(count, message):
                if message == "Visual index ready.":
                    cancel.set()
            build_index(images, folder / "db", cancel, progress)
            self.assertTrue(index_path(folder / "db").is_file())
            reader = VisualIndexReader(folder / "db", images)
            try:
                hits = reader.search(card)
                self.assertEqual(hits[0][0], CARD_ID)
                cancel.clear()
                build_index(images, folder / "db", cancel, progress)
                self.assertEqual(reader.search(card)[0][0], CARD_ID)
            finally:
                reader.close()

    def test_visual_match_expands_all_printings(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            store = CollectionStore(path / "db")
            with store.connection:
                store.connection.executemany(
                    "INSERT INTO cards(card_id,name,set_code,collector_number,nonfoil_available,foil_available) VALUES (?,?,?,?,1,1)",
                    [(CARD_ID, "Test Card", "ABC", "1"), (OTHER_ID, "Test Card", "DEF", "2")])
            matcher = CatalogMatcher(path / "db", path, "")
            try:
                with patch.object(matcher.visual, "search", return_value=[(CARD_ID, 30)]):
                    result = matcher.recognize(np.zeros((880, 630, 3), dtype=np.uint8), b"sig")
                self.assertEqual(len(result.candidates), 2)
                self.assertIsNone(result.automatic_id)
            finally:
                matcher.close()
                store.close()
