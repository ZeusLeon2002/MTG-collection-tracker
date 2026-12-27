import unittest
from unittest.mock import patch

from scanner_vision import (CardTracker, Detection, TemporalCardBuffer, card_signature,
                            cv2, frame_quality, np)


@unittest.skipIf(cv2 is None or np is None, "OpenCV no disponible")
class StabilizationTests(unittest.TestCase):
    def test_sharp_frame_is_preferred_and_card_changes_reset_buffer(self):
        rng = np.random.default_rng(7)
        sharp = rng.integers(0, 256, (880, 630, 3), dtype=np.uint8)
        blurred = cv2.GaussianBlur(sharp, (21, 21), 7)
        self.assertGreater(frame_quality(sharp), frame_quality(blurred))
        buffer = TemporalCardBuffer()
        buffer.add(Detection(None, sharp, (), card_signature(sharp)), 1)
        buffer.add(Detection(None, blurred, (), card_signature(blurred)), 1.2)
        with patch("scanner_vision._align_card", return_value=None):
            self.assertTrue(np.array_equal(buffer.best(), sharp))
        different = np.full_like(sharp, 255)
        buffer.add(Detection(None, different, (), card_signature(different)), 1.4)
        self.assertEqual(len(buffer.frames), 1)
        self.assertIsNone(buffer.best())

    def test_tracking_bridges_short_loss_and_expires(self):
        rng = np.random.default_rng(12)
        frame = rng.integers(0, 256, (600, 500, 3), dtype=np.uint8)
        corners = np.float32([[80, 60], [380, 60], [380, 480], [80, 480]])
        tracker = CardTracker()
        detection = Detection(corners, frame, (), b"")
        self.assertIs(tracker.update(frame, detection, 1.0), detection)
        shifted = cv2.warpAffine(frame, np.float32([[1, 0, 4], [0, 1, 3]]), (500, 600))
        tracked = tracker.update(shifted, None, 1.1)
        self.assertIsNotNone(tracked)
        if tracked is not None:
            np.testing.assert_allclose(tracked.corners, corners + [4, 3], atol=1.5)
        self.assertIsNone(tracker.update(shifted, None, 1.6))
