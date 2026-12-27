"""Camera-independent card detection and image quality checks."""
from dataclasses import dataclass
from collections import deque
import math
from typing import Any
try:
    import cv2 as _cv2
    import numpy as _np
    cv2: Any = _cv2
    np: Any = _np
except ImportError:
    cv2 = None
    np = None
CARD_WIDTH = 630
CARD_HEIGHT = 880

@dataclass
class Detection:
    corners: Any
    card: Any
    advice: tuple[str, ...]
    signature: bytes

def order_corners(points):
    if cv2 is None or np is None:
        raise RuntimeError('OpenCV is not installed')
    points = np.asarray(points, dtype=np.float32).reshape(4, 2)
    center = points.mean(axis=0)
    angles = np.arctan2(points[:, 1] - center[1], points[:, 0] - center[0])
    points = points[np.argsort(angles)]
    start = int(np.argmin(points[:, 0] + points[:, 1]))
    return np.roll(points, -start, axis=0).astype(np.float32)

def card_signature(card):
    if cv2 is None:
        return b''
    gray = cv2.cvtColor(card, cv2.COLOR_BGR2GRAY)
    return cv2.resize(gray, (20, 28), interpolation=cv2.INTER_AREA).tobytes()

def signature_distance(a: bytes, b: bytes) -> float:
    if not a or len(a) != len(b):
        return 255.0
    return sum((abs(x - y) for x, y in zip(a, b))) / len(a)

def quality_advice(card) -> tuple[str, ...]:
    if cv2 is None or np is None:
        return ('Install OpenCV to use the camera.',)
    gray = cv2.cvtColor(card, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(card, cv2.COLOR_BGR2HSV)
    brightness = float(gray.mean())
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    interior = hsv[int(hsv.shape[0] * 0.16):int(hsv.shape[0] * 0.78), int(hsv.shape[1] * 0.08):int(hsv.shape[1] * 0.92)]
    glare = float(((interior[:, :, 2] > 248) & (interior[:, :, 1] < 35)).mean())
    advice = []
    if brightness < 48:
        advice.append('Lighting is too low. Light the card evenly.')
    elif brightness > 215:
        advice.append('There is too much light. Reduce direct lighting.')
    if glare > 0.1:
        advice.append('Possible glare. Tilt the card or move the light.')
    if sharpness < 45:
        advice.append('Blurry image. Hold the card still and wait for focus.')
    return tuple(advice)

def frame_quality(card):
    """Estimate usable detail on a fixed scale for comparing nearby frames."""
    gray = cv2.cvtColor(cv2.resize(card, (252, 352), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (3, 3), 0.6)
    interior = gray[15:-15, 12:-12]
    sharpness = float(cv2.Laplacian(interior, cv2.CV_64F).var())
    brightness = float(interior.mean())
    exposure = min(1.0, brightness / 45, (255 - brightness) / 35)
    return sharpness * max(0.0, exposure)

def _align_card(reference, other):
    """Align two rectified cards at reduced resolution before blending."""
    size = (252, 352)
    a = cv2.cvtColor(cv2.resize(reference, size, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    b = cv2.cvtColor(cv2.resize(other, size, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    warp = np.eye(2, 3, dtype=np.float32)
    try:
        correlation, warp = cv2.findTransformECC(a, b, warp, cv2.MOTION_EUCLIDEAN, (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 20, 0.002), None, 3)
    except cv2.error:
        return None
    angle = abs(math.atan2(float(warp[1, 0]), float(warp[0, 0])))
    if correlation < 0.82 or angle > 0.08 or max(abs(float(warp[0, 2])), abs(float(warp[1, 2]))) > 8:
        return None
    warp[:, 2] *= CARD_WIDTH / size[0]
    return cv2.warpAffine(other, warp, (CARD_WIDTH, CARD_HEIGHT), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REFLECT)

class TemporalCardBuffer:
    """Keep a short history and prefer sharp, aligned frames of the same card."""

    def __init__(self):
        self.frames = deque(maxlen=5)
        self.last_seen = 0.0

    def clear(self):
        self.frames.clear()
        self.last_seen = 0.0

    def snapshot(self):
        result = TemporalCardBuffer()
        result.frames = self.frames.copy()
        result.last_seen = self.last_seen
        return result

    def add(self, detection, now):
        if self.frames and (now - self.last_seen > 0.7 or signature_distance(self.frames[-1][1], detection.signature) > 24):
            self.clear()
        self.last_seen = now
        if self.frames and now - self.frames[-1][0] < 0.12:
            return
        self.frames.append((now, detection.signature, detection.card.copy(), frame_quality(detection.card)))

    def best(self):
        if not self.frames:
            return None
        ranked = sorted(self.frames, key=lambda item: -item[3])
        _, _, reference, quality = ranked[0]
        if quality < 6:
            return None
        aligned = []
        for _, _, card, score in ranked[1:4]:
            if score < quality * 0.45:
                continue
            candidate = _align_card(reference, card)
            if candidate is not None:
                aligned.append(candidate)
        if not aligned:
            return reference
        average = np.mean(np.stack(aligned).astype(np.float32), axis=0)
        fused = cv2.addWeighted(reference, 0.65, average.astype(np.uint8), 0.35, 0)
        return fused if frame_quality(fused) >= quality * 0.85 else reference

def _card_corners(gray):
    edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 45, 140)
    edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    image_area = gray.shape[0] * gray.shape[1]
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:40]:
        area = cv2.contourArea(contour)
        if area < image_area * 0.07 or area > image_area * 0.95:
            continue
        polygon = cv2.approxPolyDP(contour, 0.025 * cv2.arcLength(contour, True), True)
        if len(polygon) != 4 or not cv2.isContourConvex(polygon):
            continue
        corners = order_corners(polygon.reshape(4, 2))
        lengths = [float(np.linalg.norm(corners[(i + 1) % 4] - corners[i])) for i in range(4)]
        short = min((lengths[0] + lengths[2]) / 2, (lengths[1] + lengths[3]) / 2)
        long = max((lengths[0] + lengths[2]) / 2, (lengths[1] + lengths[3]) / 2)
        if long < 1 or not 0.56 <= short / long <= 0.85:
            continue
        if lengths[0] + lengths[2] > lengths[1] + lengths[3]:
            corners = np.roll(corners, -1, axis=0)
        return corners
    return None

def detect_card(frame) -> Detection | None:
    if cv2 is None or np is None:
        return None
    height, width = frame.shape[:2]
    scale = min(1.0, 960 / max(width, height))
    small = cv2.resize(frame, None, fx=scale, fy=scale) if scale < 1 else frame
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    corners = _card_corners(gray)
    if corners is None:
        enhanced = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
        corners = _card_corners(enhanced)
    if corners is None:
        return None
    source = corners / scale
    return _rectify(frame, source)

def _rectify(frame, source):
    destination = np.float32([[0, 0], [CARD_WIDTH - 1, 0], [CARD_WIDTH - 1, CARD_HEIGHT - 1], [0, CARD_HEIGHT - 1]])
    matrix = cv2.getPerspectiveTransform(source.astype(np.float32), destination)
    card = cv2.warpPerspective(frame, matrix, (CARD_WIDTH, CARD_HEIGHT))
    return Detection(source, card, quality_advice(card), card_signature(card))

class CardTracker:
    """Bridge brief contour losses using optical flow and geometric checks."""

    def __init__(self):
        self.gray = None
        self.points = None
        self.corners = None
        self.detected_at = 0.0
        self.scale = 1.0

    def reset(self):
        self.gray = self.points = self.corners = None

    def update(self, frame, detection, now):
        scale = min(1.0, 640 / max(frame.shape[:2]))
        small = cv2.resize(frame, None, fx=scale, fy=scale) if scale < 1 else frame
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        if detection is not None:
            corners = np.float32(detection.corners * scale)
            mask = np.zeros(gray.shape, dtype=np.uint8)
            cv2.fillConvexPoly(mask, corners.astype(np.int32), 255)
            points = cv2.goodFeaturesToTrack(gray, 100, 0.015, 8, mask=mask)
            self.gray, self.points, self.corners = (gray, points, corners)
            self.scale, self.detected_at = (scale, now)
            return detection
        if self.gray is None or self.points is None or self.corners is None or (now - self.detected_at > 0.45) or (scale != self.scale):
            self.reset()
            return None
        next_points, status, _ = cv2.calcOpticalFlowPyrLK(self.gray, gray, self.points, None)
        if next_points is None or status is None:
            self.reset()
            return None
        back, back_status, _ = cv2.calcOpticalFlowPyrLK(gray, self.gray, next_points, None)
        if back is None or back_status is None:
            self.reset()
            return None
        error = np.linalg.norm(self.points.reshape(-1, 2) - back.reshape(-1, 2), axis=1)
        good = (status.flatten() == 1) & (back_status.flatten() == 1) & (error < 1.5)
        if int(good.sum()) < 12:
            self.reset()
            return None
        src = self.points.reshape(-1, 2)[good]
        dst = next_points.reshape(-1, 2)[good]
        transform, inliers = cv2.findHomography(src, dst, cv2.RANSAC, 2.5)
        if transform is None or inliers is None or int(inliers.sum()) < 10:
            self.reset()
            return None
        corners = cv2.perspectiveTransform(self.corners.reshape(1, 4, 2), transform)[0]
        h, w = gray.shape
        area = abs(cv2.contourArea(corners))
        old_area = abs(cv2.contourArea(self.corners))
        if not cv2.isContourConvex(corners) or old_area < 1 or (not 0.7 < area / old_area < 1.4) or np.any(corners[:, 0] < 0) or np.any(corners[:, 0] >= w) or np.any(corners[:, 1] < 0) or np.any(corners[:, 1] >= h):
            self.reset()
            return None
        self.gray = gray
        self.points = dst[inliers.flatten().astype(bool)].reshape(-1, 1, 2)
        self.corners = corners
        return _rectify(frame, corners / scale)
