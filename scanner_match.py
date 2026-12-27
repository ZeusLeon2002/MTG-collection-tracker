"""Local OCR, catalog lookup and conservative scan deduplication."""
import csv
import difflib
import io
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from image_cache import read_cached_image
from scanner_vision import cv2, np
from visual_index import VisualIndexReader

def normalize(text):
    text = unicodedata.normalize('NFKD', text.casefold())
    text = ''.join((c for c in text if not unicodedata.combining(c)))
    return ' '.join(re.findall('[a-z0-9]+', text))

def grams(text):
    return {text[i:i + 3] for i in range(max(0, len(text) - 2))}

def find_tesseract(configured=''):
    if configured and Path(configured).is_file():
        return configured
    if getattr(sys, 'frozen', False) and sys.platform == 'win32':
        bundled = Path(sys.executable).parent / 'tesseract' / 'tesseract.exe'
        if bundled.is_file():
            return str(bundled)
    found = shutil.which('tesseract')
    if found:
        return found
    for path in (Path('C:/Program Files/Tesseract-OCR/tesseract.exe'), Path('C:/Program Files (x86)/Tesseract-OCR/tesseract.exe')):
        if path.is_file():
            return str(path)
    return ''

class NameIndex:

    def __init__(self, names):
        self.aliases = defaultdict(set)
        self.postings = defaultdict(set)
        for name in names:
            for alias in (name, *name.split(' // ')):
                key = normalize(alias)
                if key:
                    self.aliases[key].add(name)
        for key in self.aliases:
            for gram in grams(key):
                self.postings[gram].add(key)

    def match(self, text):
        key = normalize(text)
        tokens = key.split()
        candidates = [key]
        while tokens and len(candidates) < 3 and (tokens[-1].isdigit() or len(tokens[-1]) == 1):
            tokens = tokens[:-1]
            candidates.append(' '.join(tokens))
        for candidate in candidates:
            if candidate in self.aliases:
                return [(name, 1.0) for name in sorted(self.aliases[candidate])]
        if len(key) < 4:
            return []
        votes = Counter()
        for gram in grams(key):
            votes.update(self.postings.get(gram, ()))
        scored = []
        for candidate, _ in votes.most_common(120):
            score = difflib.SequenceMatcher(None, key, candidate).ratio()
            if score >= 0.78:
                scored.append((score, candidate))
        if not scored:
            return []
        scored.sort(reverse=True)
        best = scored[0][0]
        names = {}
        for score, candidate in scored:
            if score < best - 0.035:
                break
            for name in self.aliases[candidate]:
                names[name] = max(score, names.get(name, 0))
        return sorted(names.items(), key=lambda item: (-item[1], item[0]))[:4]

def _ocr(image, executable, psm, language='eng'):
    if cv2 is None or not executable:
        return ('', 0.0)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    gray = cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    soft = cv2.GaussianBlur(gray, (0, 0), 1.1)
    gray = cv2.addWeighted(gray, 1.4, soft, -0.4, 0)
    ok, data = cv2.imencode('.png', gray)
    if not ok:
        return ('', 0.0)
    env = os.environ.copy()
    env['OMP_THREAD_LIMIT'] = '1'
    tessdata = Path(executable).parent / 'tessdata'
    if (tessdata / f'{language}.traineddata').is_file():
        env['TESSDATA_PREFIX'] = str(tessdata)
    if getattr(sys, 'frozen', False) and sys.platform.startswith('linux'):
        original = env.get('LD_LIBRARY_PATH_ORIG')
        if original is None:
            env.pop('LD_LIBRARY_PATH', None)
        else:
            env['LD_LIBRARY_PATH'] = original
    try:
        process = subprocess.run([executable, 'stdin', 'stdout', '-l', language, '--psm', str(psm), 'tsv'], input=data.tobytes(), capture_output=True, timeout=5, check=False, env=env, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except (OSError, subprocess.TimeoutExpired):
        return ('', 0.0)
    if process.returncode:
        return ('', 0.0)
    words = []
    confidence = []
    for row in csv.DictReader(io.StringIO(process.stdout.decode('utf-8', errors='replace')), delimiter='\t', quoting=csv.QUOTE_NONE):
        word = (row.get('text') or '').strip()
        try:
            conf = float(row.get('conf') or -1)
        except ValueError:
            continue
        if word and conf >= 0:
            words.append(word)
            confidence.extend([conf] * min(12, len(word)))
    return (' '.join(words), sum(confidence) / len(confidence) if confidence else 0.0)

def printing_matches(row, footer):
    code = str(row['set_code']).upper().strip()
    number = str(row['collector_number']).upper().strip()
    if not code or not number:
        return False
    tokens = re.findall('[A-Z0-9]+', footer.upper())
    if code not in tokens:
        return False
    normalize_number = lambda value: re.sub('^0+(?=\\d)', '', value.upper())
    normalized = normalize_number(number)
    values = {normalize_number(t) for t in tokens}
    return normalized in values or (normalized.isdigit() and normalized + 'S' in values)

@lru_cache(maxsize=256)
def _reference_features(folder, card_id):
    if cv2 is None or np is None:
        return None
    try:
        data = read_cached_image(Path(folder), card_id, 'small')
        if not data:
            return None
        image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
        if image is None:
            return None
        image = cv2.resize(image, (315, 440))
        _, descriptors = cv2.ORB_create(nfeatures=700).detectAndCompute(image, None)
        return descriptors
    except (ValueError, OSError, cv2.error):
        return None

def visual_scores(card, folder, rows):
    """Rank cached printings only. Shared artwork is not proof of an exact printing."""
    if cv2 is None or np is None or (not rows) or (len(rows) > 20):
        return {}
    gray = cv2.resize(cv2.cvtColor(card, cv2.COLOR_BGR2GRAY), (315, 440))
    _, query = cv2.ORB_create(nfeatures=700).detectAndCompute(gray, None)
    if query is None:
        return {}
    scores = {}
    matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
    for row in rows:
        ref = _reference_features(str(folder), row['card_id'])
        if ref is None or len(ref) < 2:
            continue
        pairs = matcher.knnMatch(ref, query, k=2)
        scores[row['card_id']] = sum((1 for pair in pairs if len(pair) == 2 and pair[0].distance < 0.72 * pair[1].distance))
    return scores

@dataclass
class MatchResult:
    candidates: list
    automatic_id: str | None
    message: str
    signature: bytes

class CatalogMatcher:
    """Owns a read-only SQLite connection, used only by the recognition worker."""

    def __init__(self, database_path, image_dir, executable, language='eng'):
        uri = Path(database_path).resolve().as_uri() + '?mode=ro'
        self.db = sqlite3.connect(uri, uri=True)
        self.db.row_factory = sqlite3.Row
        self.image_dir = image_dir
        self.executable = executable
        self.language = language
        self.index = NameIndex((r[0] for r in self.db.execute("SELECT name FROM cards UNION SELECT display_name FROM cards WHERE display_name != ''")))
        self.visual = VisualIndexReader(database_path, image_dir)

    def close(self):
        self.visual.close()
        self.db.close()

    def _visual_candidates(self, card, signature):
        hits = self.visual.search(card)
        if not hits:
            return MatchResult([], None, 'The card was not identified. Move it closer or use manual search.', signature)
        names = {}
        for card_id, score in hits:
            row = self.db.execute('SELECT name FROM cards WHERE card_id=?', (card_id,)).fetchone()
            if row:
                names[row['name']] = max(score, names.get(row['name'], 0))
        if not names:
            return MatchResult([], None, 'The image is not in the local catalog.', signature)
        best = max(names.values())
        names = {name: score for name, score in names.items() if score >= best * 0.8}
        rows = []
        for name, score in sorted(names.items(), key=lambda item: -item[1]):
            for row in self.db.execute('SELECT * FROM cards WHERE name=? COLLATE NOCASE ORDER BY set_code, collector_number', (name,)):
                rows.append(dict(row, match_score=min(99, round(100 * score / (score + 10)))))
        exact = False
        if len(rows) > 1 and self.executable:
            h, w = card.shape[:2]
            footer = card[int(h * 0.87):int(h * 0.995), int(w * 0.03):int(w * 0.97)]
            text, confidence = _ocr(footer, self.executable, 6, self.language)
            narrowed = [r for r in rows if printing_matches(r, text)] if confidence >= 45 else []
            if narrowed:
                rows = narrowed
                exact = len(rows) == 1
        auto = rows[0]['card_id'] if len(rows) == 1 and (exact or best >= 18) else None
        message = 'Visual match identified.' if auto else 'Visual match. Select the correct printing.'
        return MatchResult(rows, auto, message, signature)

    def recognize(self, card, signature):
        if cv2 is None:
            return MatchResult([], None, 'OpenCV is not installed.', signature)
        height, width = card.shape[:2]
        title = card[int(height * 0.04):int(height * 0.095), int(width * 0.075):int(width * 0.8)]
        text, confidence = _ocr(title, self.executable, 7, self.language)
        names = self.index.match(text) if confidence >= 45 else []
        if not names:
            rotated = cv2.rotate(card, cv2.ROTATE_180)
            title = rotated[int(height * 0.04):int(height * 0.095), int(width * 0.075):int(width * 0.8)]
            text2, confidence2 = _ocr(title, self.executable, 7, self.language)
            names = self.index.match(text2) if confidence2 >= 45 else []
            if names:
                card, text, confidence = (rotated, text2, confidence2)
        if not names:
            return self._visual_candidates(card, signature)
        rows = []
        for name, score in names:
            for row in self.db.execute('SELECT * FROM cards WHERE (name=? COLLATE NOCASE OR display_name=? COLLATE NOCASE) ORDER BY set_code, collector_number', (name, name)):
                rows.append(dict(row, name_score=score))
        exact_print = False
        if len(rows) > 1:
            footer = card[int(height * 0.87):int(height * 0.995), int(width * 0.03):int(width * 0.97)]
            footer_text, footer_conf = _ocr(footer, self.executable, 6, self.language)
            narrowed = [row for row in rows if printing_matches(row, footer_text)] if footer_conf >= 45 else []
            if narrowed:
                rows = narrowed
                exact_print = len(rows) == 1
        scores = visual_scores(card, self.image_dir, rows)
        rows.sort(key=lambda r: (-r['name_score'], -scores.get(r['card_id'], -1), r['set_code'], r['collector_number']))
        for row in rows:
            row['match_score'] = round(row['name_score'] * confidence)
        auto = None
        if len(rows) == 1 and confidence >= 70 and (rows[0]['name_score'] >= 0.94):
            auto = rows[0]['card_id']
        message = 'Printing identified.' if auto else 'Select the correct printing.' if rows else 'No catalog matches found.'
        if exact_print:
            message = 'Set and collector number identified.'
        if len(rows) > 30:
            message += ' ' + tr('There are {count} possible printings. Use manual search to narrow it down.').format(count=len(rows))
        return MatchResult(rows, auto, message, signature)

class ScanGate:
    """Require two consecutive detections and never auto-add the last accepted ID again."""

    def __init__(self):
        self.previous = None
        self.count = 0
        self.last_added = None

    def observe(self, card_id):
        if not card_id:
            self.previous = None
            self.count = 0
            return False
        if card_id == self.previous:
            self.count += 1
        else:
            self.previous, self.count = (card_id, 1)
        if self.count >= 2 and card_id != self.last_added:
            self.last_added = card_id
            return True
        return False

    def mark_added(self, card_id):
        self.last_added = card_id
        self.previous, self.count = (card_id, 0)
