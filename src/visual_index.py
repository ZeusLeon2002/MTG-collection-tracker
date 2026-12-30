"""Incremental, entirely local visual index of cached card images."""
import os
import re
import sqlite3
import time
from functools import lru_cache
from pathlib import Path
from scanner_vision import cv2, np
from i18n import tr
_FILE = re.compile('^([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})(?:\\.(small|large))?\\.(jpg|webp|png)$', re.I)
_VERSION = 1
_POPCOUNT = tuple((i.bit_count() for i in range(256)))

def indexable_count(folder):
    ids = set()
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                match = _FILE.fullmatch(entry.name)
                if match and entry.is_file():
                    ids.add(match.group(1).lower())
    except FileNotFoundError:
        pass
    return len(ids)

def index_path(database):
    return Path(database).with_name('visual_index.sqlite3')

def _art(image):
    h, w = image.shape[:2]
    return image[int(h * 0.19):int(h * 0.52), int(w * 0.09):int(w * 0.91)]

def _hash(image):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    gray = cv2.resize(gray, (32, 32), interpolation=cv2.INTER_AREA).astype('float32')
    low = cv2.dct(gray)[:8, :8].copy()
    median = np.median(low.flatten()[1:])
    bits = low > median
    bits[0, 0] = False
    return np.packbits(bits.flatten()).tobytes()

def _fingerprint(image):
    image = cv2.resize(image, (315, 440), interpolation=cv2.INTER_AREA)
    art = _art(image)
    hsv = cv2.cvtColor(art, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [12, 4], [0, 180, 0, 256])
    hist = np.rint(hist.flatten() * (255 / max(float(hist.sum()), 1))).astype('uint8')
    return (_hash(image), _hash(art), hist.tobytes())

def _decode(path):
    try:
        return cv2.imdecode(np.frombuffer(Path(path).read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    except (OSError, ValueError, cv2.error):
        return None

def build_index(folder, database, cancel, progress, continuous=True):
    """Update changed files in batches. Existing entries remain usable while indexing."""
    if cv2 is None or np is None:
        return
    folder = Path(folder)
    path = index_path(database)
    db = sqlite3.connect(path, timeout=15)
    try:
        db.execute('PRAGMA journal_mode=WAL')
        db.execute('CREATE TABLE IF NOT EXISTS images (id TEXT PRIMARY KEY, file TEXT, size INTEGER, mtime INTEGER, version INTEGER, full BLOB, art BLOB, color BLOB)')
        db.commit()
        while not cancel.is_set():
            existing = {r[0]: r[1:] for r in db.execute('SELECT id, file, size, mtime, version FROM images')}
            files = {}
            try:
                with os.scandir(folder) as entries:
                    for entry in entries:
                        if cancel.is_set():
                            return
                        match = _FILE.fullmatch(entry.name)
                        if not match or not entry.is_file():
                            continue
                        card_id, size, _ = match.groups()
                        priority = {'small': 0, None: 1, 'large': 2}[size.lower() if size else None]
                        card_id = card_id.lower()
                        if card_id not in files or priority > files[card_id][0]:
                            files[card_id] = (priority, entry.name)
            except FileNotFoundError:
                pass
            done = 0
            progress(len(existing), 'Preparing visual index…')
            for card_id, (_, name) in files.items():
                if cancel.is_set():
                    db.commit()
                    return
                file = folder / name
                try:
                    stat = file.stat()
                except OSError:
                    continue
                stamp = (name, stat.st_size, stat.st_mtime_ns, _VERSION)
                if existing.get(card_id) == stamp:
                    continue
                image = _decode(file)
                if image is None:
                    continue
                try:
                    full, art, color = _fingerprint(image)
                except (ValueError, cv2.error):
                    continue
                db.execute('INSERT OR REPLACE INTO images VALUES (?, ?, ?, ?, ?, ?, ?, ?)', (card_id, *stamp, full, art, color))
                done += 1
                if done % 100 == 0:
                    db.commit()
                    progress(db.execute('SELECT COUNT(*) FROM images').fetchone()[0], 'Indexing local images…')
            db.commit()
            removed = [(card_id,) for card_id in existing if card_id not in files]
            if removed:
                db.executemany('DELETE FROM images WHERE id=?', removed)
                db.commit()
            progress(db.execute('SELECT COUNT(*) FROM images').fetchone()[0], tr('Visual index ready.'))
            if not continuous:
                return
            cancel.wait(30)
    finally:
        db.close()

@lru_cache(maxsize=256)
def _art_features(path, mtime):
    image = _decode(path)
    if image is None:
        return None
    image = cv2.resize(image, (315, 440), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(_art(image), cv2.COLOR_BGR2GRAY)
    points, descriptors = cv2.ORB_create(nfeatures=500, edgeThreshold=12).detectAndCompute(gray, None)
    if descriptors is None:
        return None
    return (np.float32([p.pt for p in points]), descriptors)

class VisualIndexReader:
    """Vectorized hash retrieval followed by local geometric verification."""

    def __init__(self, database, folder):
        self.path = index_path(database)
        self.folder = Path(folder)
        self.db = None
        self.version = None
        self.checked = 0.0
        self.ids = []
        self.files = []
        self.full = self.art = self.color = None

    def close(self):
        if self.db is not None:
            self.db.close()

    def _refresh(self):
        now = time.monotonic()
        if self.db is not None and now - self.checked < 10:
            return
        self.checked = now
        if self.db is None:
            if not self.path.is_file():
                return
            self.db = sqlite3.connect(self.path.resolve().as_uri() + '?mode=ro', uri=True, timeout=2)
        try:
            self.db.execute('BEGIN')
            version = self.db.execute('PRAGMA data_version').fetchone()[0]
            if version == self.version:
                self.db.commit()
                return
            count = self.db.execute('SELECT COUNT(*) FROM images WHERE version=?', (_VERSION,)).fetchone()[0]
            ids = []
            files = []
            full = np.empty((count, 8), dtype=np.uint8)
            art = np.empty((count, 8), dtype=np.uint8)
            color = np.empty((count, 48), dtype=np.uint8)
            for index, row in enumerate(self.db.execute('SELECT id, file, full, art, color FROM images WHERE version=?', (_VERSION,))):
                ids.append(row[0])
                files.append(row[1])
                full[index] = np.frombuffer(row[2], dtype=np.uint8)
                art[index] = np.frombuffer(row[3], dtype=np.uint8)
                color[index] = np.frombuffer(row[4], dtype=np.uint8)
            self.db.commit()
        except sqlite3.OperationalError:
            self.db.rollback()
            return
        self.ids = ids
        self.files = files
        if count:
            self.full = full
            self.art = art
            self.color = color
        else:
            self.full = self.art = self.color = None
        self.version = version

    def search(self, card, limit=16):
        if cv2 is None or np is None:
            return []
        self._refresh()
        if self.full is None or self.art is None or self.color is None:
            return []
        lookup = np.array(_POPCOUNT, dtype=np.uint8)
        best = {}
        for image in (card, cv2.rotate(card, cv2.ROTATE_180)):
            full, art, color = _fingerprint(image)

            def distance(matrix, value):
                return lookup[np.bitwise_xor(matrix, np.frombuffer(value, dtype=np.uint8))].sum(axis=1)
            color_distance = np.abs(self.color.astype(np.int16) - np.frombuffer(color, dtype=np.uint8)).sum(axis=1)
            scores = distance(self.art, art) * 1.5 + distance(self.full, full) + color_distance * 0.06
            indexes = np.argsort(scores)[:limit]
            gray = cv2.cvtColor(_art(cv2.resize(image, (315, 440))), cv2.COLOR_BGR2GRAY)
            points, descriptors = cv2.ORB_create(nfeatures=500, edgeThreshold=12).detectAndCompute(gray, None)
            if descriptors is None:
                continue
            query_points = np.float32([p.pt for p in points])
            matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
            for i in indexes:
                path = self.folder / self.files[i]
                try:
                    ref = _art_features(str(path), path.stat().st_mtime_ns)
                    if ref is None or len(descriptors) < 2:
                        continue
                    ref_points, ref_desc = ref
                    pairs = matcher.knnMatch(ref_desc, descriptors, k=2)
                    good = [p[0] for p in pairs if len(p) == 2 and p[0].distance < 0.72 * p[1].distance]
                    if len(good) < 10:
                        continue
                    src = np.float32([ref_points[m.queryIdx] for m in good])
                    dst = np.float32([query_points[m.trainIdx] for m in good])
                    _, mask = cv2.findHomography(src, dst, cv2.RANSAC, 4.0)
                    inliers = int(mask.sum()) if mask is not None else 0
                    if inliers >= 10 and inliers / len(good) >= 0.35:
                        card_id = self.ids[i]
                        best[card_id] = max(best.get(card_id, 0), inliers)
                except (OSError, ValueError, cv2.error):
                    continue
        return sorted(best.items(), key=lambda pair: -pair[1])
