"""Estimate missing thumbnail downloads using the local catalog and cache."""
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path
_FILE = re.compile('^([0-9a-f-]{36})(?:\\.(small|large))?\\.(jpg|webp|png)$', re.I)
_DEFAULT_THUMB_BYTES = 20000

def estimate_images(database, folder, languages=None):
    uri = Path(database).resolve().as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db:
        selected_languages = {str(language).strip().lower() for language in languages} if languages is not None else None
        if selected_languages is None:
            rows = db.execute('SELECT card_id FROM cards')
        elif selected_languages:
            placeholders = ','.join(('?' for _ in selected_languages))
            rows = db.execute(f'SELECT card_id FROM cards WHERE lower(lang) IN ({placeholders})', tuple(sorted(selected_languages)))
        else:
            rows = ()
        ids = {row[0].lower() for row in rows}
    cached = set()
    samples = []
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                match = _FILE.fullmatch(entry.name)
                if not match or not entry.is_file():
                    continue
                card_id, size, _ = match.groups()
                if card_id.lower() not in ids:
                    continue
                cached.add(card_id.lower())
                if size and size.lower() == 'small' and (len(samples) < 512):
                    try:
                        samples.append(entry.stat().st_size)
                    except OSError:
                        pass
    except FileNotFoundError:
        pass
    average = sum(samples) / len(samples) if samples else _DEFAULT_THUMB_BYTES
    missing = len(ids - cached)
    return {'total': len(ids), 'cached': len(cached), 'missing': missing, 'bytes': round(missing * average)}
