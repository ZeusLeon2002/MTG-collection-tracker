import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from collection_store import CollectionStore
from scanner_match import CatalogMatcher, NameIndex, ScanGate, _ocr, printing_matches
from scanner_vision import cv2, np, detect_card, quality_advice, signature_distance


class ScannerLogicTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name)
        self.store = CollectionStore(self.path / "db")
        with self.store.connection:
            self.store.connection.executemany(
                """INSERT INTO cards(card_id,name,set_code,collector_number,nonfoil_available,foil_available)
                   VALUES (?,?,?,?,1,1)""",
                [("a", "Winds of Change", "LEG", "1"),
                 ("b", "Winds of Change", "ME3", "42"),
                 ("c", "Unique Spell", "ABC", "7")],
            )

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_name_matching_and_duplicate_gate(self):
        index = NameIndex(["Winds of Change", "Fire // Ice", "Unique Spell"])
        self.assertEqual(index.match("Winds of Change")[0], ("Winds of Change", 1.0))
        self.assertEqual(index.match("Fire")[0][0], "Fire // Ice")
        self.assertEqual(index.match("Winds of Changa")[0][0], "Winds of Change")
        gate = ScanGate()
        self.assertFalse(gate.observe("a"))
        self.assertTrue(gate.observe("a"))
        self.assertFalse(gate.observe(None))
        self.assertFalse(gate.observe("a"))
        self.assertFalse(gate.observe("a"))
        self.assertFalse(gate.observe("b"))
        self.assertTrue(gate.observe("b"))
        gate.mark_added("a")
        self.assertFalse(gate.observe("a"))
        self.assertFalse(gate.observe("a"))

    def test_ambiguous_printing_never_auto_adds_without_footer(self):
        matcher = CatalogMatcher(self.path / "db", self.path, "unused")
        try:
            with patch("scanner_match._ocr", side_effect=[("Winds of Change", 95), ("", 0)]):
                result = matcher.recognize(np.zeros((880, 630, 3), dtype=np.uint8), b"sig")
            self.assertIsNone(result.automatic_id)
            self.assertEqual(len(result.candidates), 2)
            with patch("scanner_match._ocr", side_effect=[("Winds of Change", 95), ("42 ME3 EN", 90)]):
                result = matcher.recognize(np.zeros((880, 630, 3), dtype=np.uint8), b"sig")
            self.assertEqual(result.automatic_id, "b")
            with patch("scanner_match._ocr", return_value=("Unique Spell", 94)):
                result = matcher.recognize(np.zeros((880, 630, 3), dtype=np.uint8), b"sig")
            self.assertEqual(result.automatic_id, "c")
        finally:
            matcher.close()

    def test_batch_is_atomic_and_finish_checked(self):
        with self.assertRaises(ValueError):
            self.store.add_cards_batch([("a", "Normal", 2), ("missing", "Foil", 1)])
        self.assertEqual(self.store.inventory(), [])
        self.store.add_cards_batch([("a", "Normal", 2), ("a", "Foil", 1)])
        self.assertEqual(sum(r["quantity"] for r in self.store.inventory()), 3)

    def test_printing_requires_code_and_number(self):
        row = {"set_code": "ME3", "collector_number": "42"}
        self.assertTrue(printing_matches(row, "042 ME3 EN"))
        self.assertFalse(printing_matches(row, "42 LEG EN"))
        self.assertFalse(printing_matches(row, "142 ME3 EN"))

    @unittest.skipIf(cv2 is None or np is None, "OpenCV no disponible")
    def test_capture_releases_camera_and_stops_workers(self):
        from scanner_runtime import ScannerRuntime, ScannerSignals
        signals = ScannerSignals()
        runtime = ScannerRuntime(signals, 1, 0, self.path / "db", self.path, "")
        frames = []
        signals.frame.connect(lambda generation, image, signature, advice: frames.append(image))
        class Camera:
            def __init__(self):
                self.reads = 0
                self.released = False
            def isOpened(self):
                return True
            def set(self, *_args):
                return True
            def read(self):
                self.reads += 1
                if self.reads > 1:
                    runtime.cancel.set()
                    return False, None
                return True, np.zeros((100, 100, 3), dtype=np.uint8)
            def release(self):
                self.released = True
        camera = Camera()
        with patch("scanner_runtime.cv2.VideoCapture", return_value=camera), \
             patch("scanner_runtime.detect_card", return_value=None):
            runtime._capture()
        self.assertEqual(len(frames), 1)
        self.assertTrue(camera.released)
        self.assertTrue(runtime.cancel.is_set())

    @unittest.skipIf(cv2 is None or np is None, "OpenCV no disponible")
    def test_card_detection_and_quality(self):
        card = np.full((880, 630, 3), 150, dtype=np.uint8)
        cv2.putText(card, "Test card", (40, 90), cv2.FONT_HERSHEY_SIMPLEX, 2, (15, 15, 15), 4)
        cv2.rectangle(card, (0, 0), (629, 879), (0, 0, 0), 10)
        frame = np.full((1050, 900, 3), 220, dtype=np.uint8)
        frame[80:960, 135:765] = card
        detection = detect_card(frame)
        self.assertIsNotNone(detection)
        if detection is not None:
            self.assertEqual(detection.card.shape[:2], (880, 630))
            self.assertEqual(signature_distance(detection.signature, detection.signature), 0)
        self.assertTrue(any("Lighting is too low" in x for x in quality_advice(np.zeros_like(card))))

    @unittest.skipIf(not shutil.which("tesseract") or cv2 is None, "Tesseract u OpenCV no disponible")
    def test_local_ocr_on_generated_text(self):
        image = np.full((100, 600, 3), 230, dtype=np.uint8)
        cv2.putText(image, "Winds of Change", (15, 70), cv2.FONT_HERSHEY_SIMPLEX, 1.7, (15, 15, 15), 3)
        text, confidence = _ocr(image, shutil.which("tesseract"), 7)
        self.assertIn("Winds of Change", text)
        self.assertGreater(confidence, 60)


class ScannerUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_scanner_queue_and_auto_dedup(self):
        from PySide6.QtWidgets import QSpinBox
        from scanner_match import MatchResult
        from scanner_ui import ScannerDialog
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            store = CollectionStore(p / "db")
            with store.connection:
                store.connection.execute(
                    "INSERT INTO cards(card_id,name,set_code,collector_number,nonfoil_available,foil_available) "
                    "VALUES ('a','Alpha','AAA','1',1,1)")
            card = dict(store.get_card("a"))
            with patch.object(ScannerDialog, "start_camera"), patch("scanner_ui.load_preview", return_value=None):
                dialog = ScannerDialog(store, p / "db", p / "images")
                dialog.generation = 1
                dialog.signature = b"same"
                dialog.good_frame = True
                import time
                dialog.last_seen = time.monotonic()
                result = MatchResult([card], "a", "OK", b"same")
                dialog._result(1, result)
                dialog._result(1, result)
                dialog._result(1, result)
                self.assertEqual(dialog.pending.rowCount(), 1)
                spin = dialog.pending.cellWidget(0, 3)
                assert isinstance(spin, QSpinBox)
                self.assertEqual(spin.value(), 1)
                dialog.save_pending()
                self.assertEqual(store.inventory()[0]["quantity"], 1)
                dialog.reject()
                self.app.processEvents()
            store.close()

    def test_scanner_language_filter_blocks_foreign_auto_match(self):
        from scanner_match import MatchResult
        from scanner_ui import ScannerDialog
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            store = CollectionStore(p / "db")
            with store.connection:
                store.connection.executemany(
                    "INSERT INTO cards(card_id,name,lang,set_code,collector_number,nonfoil_available) "
                    "VALUES (?,?,?,?,?,1)",
                    [("en", "Alpha", "en", "AAA", "1"), ("es", "Alpha", "es", "BBB", "1")],
                )
            foreign = dict(store.get_card("es"))
            with patch.object(ScannerDialog, "start_camera"), patch("scanner_ui.load_preview", return_value=None):
                dialog = ScannerDialog(store, p / "db", p / "images")
                dialog.generation = 1
                dialog.signature = b"same"
                dialog.good_frame = True
                import time
                dialog.last_seen = time.monotonic()
                dialog.language_filter.set_selected_languages({"en"})
                self.assertEqual(store.get_preference("scanner_filter_languages", ""), "en")
                result = MatchResult([foreign], "es", "Match", b"same")
                dialog._result(1, result)
                dialog._result(1, result)
                self.assertEqual(dialog.pending.rowCount(), 0)
                self.assertEqual(dialog.candidate_list.count(), 0)
                dialog.reject()
                self.app.processEvents()
            store.close()


if __name__ == "__main__":
    unittest.main()
