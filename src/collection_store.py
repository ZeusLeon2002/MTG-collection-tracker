import csv
from datetime import date, datetime, timezone
import sqlite3
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
IMPORT_NAME_ALIASES = {'detect intrusion': 'Spider-Sense', 'surris, spidersilk innovator': 'Peter Parker // Amazing Spider-Man', 'surris, silk-tech vanguard': 'Peter Parker // Amazing Spider-Man', 'vazin, two-faced trickster': 'Chameleon, Master of Disguise'}
MAX_SQLITE_INTEGER = 2**63 - 1

class CollectionStore:
    SCHEMA_VERSION = 7
    MAX_MIGRATED_INDIVIDUAL_COPIES = 2_000_000

    def __init__(self, database_path: Path):
        database_path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(database_path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute('PRAGMA foreign_keys = ON')
        self._fts_available = False
        version = self.connection.execute('PRAGMA user_version').fetchone()[0]
        if version > self.SCHEMA_VERSION:
            self.connection.close()
            raise RuntimeError('This database was created by a newer version. Open it with that version to avoid incompatible changes.')
        self._create_schema()

    def get_preference(self, key: str, default: Any=True) -> Any:
        row = self.connection.execute('SELECT value FROM app_meta WHERE key = ?', (key,)).fetchone()
        if row is None:
            return default
        if not isinstance(default, bool):
            return row['value']
        return row['value'] == '1'

    def set_preference(self, key: str, value: bool | str):
        stored_value = ('1' if value else '0') if isinstance(value, bool) else str(value)
        with self.connection:
            self.connection.execute('INSERT INTO app_meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value', (key, stored_value))

    def card_count(self) -> int:
        return self.connection.execute('SELECT COUNT(*) FROM cards').fetchone()[0]

    def _create_schema(self):
        with self.connection:
            self.connection.executescript("\n                CREATE TABLE IF NOT EXISTS cards (\n                    card_id TEXT PRIMARY KEY,\n                    name TEXT NOT NULL,\n                    display_name TEXT NOT NULL DEFAULT '',\n                    oracle_id TEXT NOT NULL DEFAULT '',\n                    lang TEXT NOT NULL DEFAULT '',\n                    set_code TEXT NOT NULL DEFAULT '',\n                    set_name TEXT NOT NULL DEFAULT '',\n                    collector_number TEXT NOT NULL DEFAULT '',\n                    rarity TEXT NOT NULL DEFAULT '',\n                    nonfoil_available INTEGER NOT NULL DEFAULT 0,\n                    foil_available INTEGER NOT NULL DEFAULT 0,\n                    price_usd REAL,\n                    price_foil_usd REAL,\n                    color_identity TEXT NOT NULL DEFAULT ''\n                );\n                CREATE INDEX IF NOT EXISTS cards_name_idx ON cards(name COLLATE NOCASE);\n                CREATE INDEX IF NOT EXISTS cards_set_idx ON cards(set_code COLLATE NOCASE);\n                CREATE TABLE IF NOT EXISTS inventory (\n                    card_id TEXT NOT NULL,\n                    finish TEXT NOT NULL CHECK (finish IN ('Normal', 'Foil')),\n                    quantity INTEGER NOT NULL CHECK (quantity > 0),\n                    PRIMARY KEY (card_id, finish)\n                );\n                CREATE TABLE IF NOT EXISTS app_meta (\n                    key TEXT PRIMARY KEY,\n                    value TEXT NOT NULL\n                );\n                CREATE TABLE IF NOT EXISTS decks (\n                    id INTEGER PRIMARY KEY,\n                    name TEXT NOT NULL,\n                    format TEXT NOT NULL,\n                    notes TEXT NOT NULL DEFAULT '',\n                    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0, 1))\n                );\n                CREATE TABLE IF NOT EXISTS deck_cards (\n                    deck_id INTEGER NOT NULL REFERENCES decks(id) ON DELETE CASCADE,\n                    card_id TEXT NOT NULL,\n                    finish TEXT NOT NULL CHECK (finish IN ('Normal', 'Foil')),\n                    section TEXT NOT NULL CHECK (section IN ('main', 'commander', 'sideboard')),\n                    proxy INTEGER NOT NULL CHECK (proxy IN (0, 1)),\n                    quantity INTEGER NOT NULL CHECK (quantity > 0),\n                    PRIMARY KEY (deck_id, card_id, finish, section, proxy)\n                );\n                CREATE INDEX IF NOT EXISTS deck_cards_card_idx ON deck_cards(card_id, finish, proxy);\n                CREATE TABLE IF NOT EXISTS card_rules (\n                    card_id TEXT PRIMARY KEY,\n                    payload TEXT NOT NULL\n                );\n                CREATE TABLE IF NOT EXISTS inventory_profiles (\n                    card_id TEXT NOT NULL, finish TEXT NOT NULL CHECK (finish IN ('Normal', 'Foil')),\n                    location TEXT NOT NULL DEFAULT '', condition TEXT NOT NULL DEFAULT 'Near Mint', notes TEXT NOT NULL DEFAULT '',\n                    date_added TEXT,\n                    PRIMARY KEY(card_id, finish)\n                );\n                CREATE TABLE IF NOT EXISTS wishlist (\n                    card_id TEXT PRIMARY KEY, quantity INTEGER NOT NULL DEFAULT 1 CHECK(quantity > 0), notes TEXT NOT NULL DEFAULT ''\n                );\n                ")
            profile_columns = {row[1] for row in self.connection.execute('PRAGMA table_info(inventory_profiles)')}
            if 'date_added' not in profile_columns:
                self.connection.execute('ALTER TABLE inventory_profiles ADD COLUMN date_added TEXT')
            self.connection.executescript('''
                CREATE TABLE IF NOT EXISTS inventory_copies (
                    copy_id INTEGER PRIMARY KEY,
                    card_id TEXT NOT NULL,
                    finish TEXT NOT NULL CHECK (finish IN ('Normal', 'Foil')),
                    condition TEXT NOT NULL DEFAULT 'Near Mint',
                    location TEXT NOT NULL DEFAULT '',
                    date_added TEXT,
                    notes TEXT NOT NULL DEFAULT '',
                    purchase_price REAL
                );
                CREATE INDEX IF NOT EXISTS inventory_copies_print_idx ON inventory_copies(card_id, finish, copy_id);
                CREATE TABLE IF NOT EXISTS deck_copy_assignments (
                    copy_id INTEGER PRIMARY KEY REFERENCES inventory_copies(copy_id) ON DELETE CASCADE,
                    deck_id INTEGER NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
                    section TEXT NOT NULL CHECK (section IN ('main', 'commander', 'sideboard'))
                );
                CREATE INDEX IF NOT EXISTS deck_copy_assignments_deck_idx ON deck_copy_assignments(deck_id, section);
            ''')
            deck_columns = {row[1] for row in self.connection.execute('PRAGMA table_info(decks)')}
            if 'active' not in deck_columns:
                self.connection.execute('ALTER TABLE decks ADD COLUMN active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0, 1))')
            columns = {row[1] for row in self.connection.execute('PRAGMA table_info(cards)').fetchall()}
            if 'color_identity' not in columns or 'lang' not in columns or 'oracle_id' not in columns or ('display_name' not in columns):
                self._backup_before_migration()
                with self.connection:
                    if 'color_identity' not in columns:
                        self.connection.execute("ALTER TABLE cards ADD COLUMN color_identity TEXT NOT NULL DEFAULT ''")
                    if 'lang' not in columns:
                        self.connection.execute("ALTER TABLE cards ADD COLUMN lang TEXT NOT NULL DEFAULT ''")
                    if 'oracle_id' not in columns:
                        self.connection.execute("ALTER TABLE cards ADD COLUMN oracle_id TEXT NOT NULL DEFAULT ''")
                    if 'display_name' not in columns:
                        self.connection.execute("ALTER TABLE cards ADD COLUMN display_name TEXT NOT NULL DEFAULT ''")
                        self.connection.execute("DELETE FROM app_meta WHERE key = 'catalog_signature'")
            self.connection.execute('CREATE INDEX IF NOT EXISTS cards_display_name_idx ON cards(display_name COLLATE NOCASE)')
            self.connection.execute('CREATE INDEX IF NOT EXISTS cards_oracle_id_idx ON cards(oracle_id)')
            self._create_search_index()
            self._migrate_inventory_copies()
            self.connection.execute(f'PRAGMA user_version = {self.SCHEMA_VERSION}')

    def _migrate_inventory_copies(self):
        migrated = self.connection.execute("SELECT 1 FROM app_meta WHERE key='individual_copies_migrated'").fetchone()
        if migrated:
            return
        total = self.connection.execute('SELECT COALESCE(SUM(quantity), 0) FROM inventory').fetchone()[0]
        if total > self.MAX_MIGRATED_INDIVIDUAL_COPIES:
            raise RuntimeError(
                f'This collection has {total:,} copies, above the safe automatic migration limit. '
                'The original inventory has not been changed.'
            )
        if total:
            self._backup_before_migration()
        with self.connection:
            profiles = {(row['card_id'], row['finish']): row for row in self.connection.execute('SELECT * FROM inventory_profiles')}
            pool = {}
            batch = []
            for row in self.connection.execute('SELECT card_id,finish,quantity FROM inventory ORDER BY card_id,finish'):
                profile = profiles.get((row['card_id'], row['finish']))
                values = (row['card_id'], row['finish'], profile['condition'] if profile else 'Near Mint',
                          profile['location'] if profile else '', profile['date_added'] if profile else None,
                          profile['notes'] if profile else '')
                for _ in range(row['quantity']):
                    batch.append(values)
                    if len(batch) == 10_000:
                        self.connection.executemany(
                            'INSERT INTO inventory_copies(card_id,finish,condition,location,date_added,notes) VALUES (?,?,?,?,?,?)', batch)
                        batch.clear()
                if batch:
                    self.connection.executemany(
                        'INSERT INTO inventory_copies(card_id,finish,condition,location,date_added,notes) VALUES (?,?,?,?,?,?)', batch)
                    batch.clear()
                pool[(row['card_id'], row['finish'])] = [item[0] for item in self.connection.execute(
                    'SELECT copy_id FROM inventory_copies WHERE card_id=? AND finish=? ORDER BY copy_id',
                    (row['card_id'], row['finish']))]
            assignments = self.connection.execute('''SELECT deck_id,card_id,finish,section,quantity FROM deck_cards
                WHERE proxy=0 ORDER BY deck_id,section,card_id,finish''').fetchall()
            used = {}
            for row in assignments:
                key = (row['card_id'], row['finish'])
                start = used.get(key, 0)
                end = start + row['quantity']
                ids = pool.get(key, [])[start:end]
                if len(ids) != row['quantity']:
                    raise RuntimeError('A deck reserves more physical copies than the inventory contains; migration stopped safely.')
                self.connection.executemany(
                    'INSERT INTO deck_copy_assignments(copy_id,deck_id,section) VALUES (?,?,?)',
                    ((copy_id, row['deck_id'], row['section']) for copy_id in ids),
                )
                used[key] = end
            self.connection.execute("INSERT INTO app_meta(key,value) VALUES('individual_copies_migrated','1')")

    def _create_search_index(self):
        """Use SQLite's trigram FTS index when the bundled SQLite supports it."""
        try:
            exists = self.connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='card_name_search'"
            ).fetchone()
            if not exists:
                self.connection.execute(
                    "CREATE VIRTUAL TABLE card_name_search USING fts5(card_id UNINDEXED, name, display_name, tokenize='trigram')"
                )
                self.connection.execute(
                    'INSERT INTO card_name_search(rowid, card_id, name, display_name) '
                    'SELECT rowid, card_id, name, display_name FROM cards'
                )
            self.connection.executescript("""
                CREATE TRIGGER IF NOT EXISTS cards_search_insert AFTER INSERT ON cards BEGIN
                    INSERT INTO card_name_search(rowid, card_id, name, display_name)
                    VALUES (new.rowid, new.card_id, new.name, new.display_name);
                END;
                CREATE TRIGGER IF NOT EXISTS cards_search_update AFTER UPDATE ON cards BEGIN
                    DELETE FROM card_name_search WHERE rowid = old.rowid;
                    INSERT INTO card_name_search(rowid, card_id, name, display_name)
                    VALUES (new.rowid, new.card_id, new.name, new.display_name);
                END;
                CREATE TRIGGER IF NOT EXISTS cards_search_delete AFTER DELETE ON cards BEGIN
                    DELETE FROM card_name_search WHERE rowid = old.rowid;
                END;
            """)
            self._fts_available = True
        except sqlite3.OperationalError:
            # Older system SQLite builds can lack FTS5/trigram support.
            self._fts_available = False

    def _backup_before_migration(self):
        """Keep a complete SQLite snapshot before changing a legacy schema."""
        database = Path(self.connection.execute('PRAGMA database_list').fetchone()[2])
        if not database or not database.is_file():
            return
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        backup_path = database.with_name(f'{database.stem}.pre-migration-{stamp}{database.suffix}')
        backup = sqlite3.connect(backup_path)
        try:
            self.connection.backup(backup)
        finally:
            backup.close()

    @staticmethod
    def _as_bool(value: str) -> int:
        return int(str(value).strip().lower() in {'true', '1', 'yes'})

    @staticmethod
    def _as_price(value: str):
        if not value:
            return None
        try:
            return float(Decimal(value))
        except (InvalidOperation, ValueError):
            return None

    @staticmethod
    def _set_code(uri: str) -> str:
        parts = [part for part in urlparse(uri).path.split('/') if part]
        if len(parts) >= 3 and parts[0] == 'card':
            return parts[1].upper()
        return ''

    def sync_catalog(self, csv_path: Path) -> int:
        if not csv_path.is_file():
            raise FileNotFoundError(f'Catalog not found: {csv_path}')
        stat = csv_path.stat()
        signature = f'{csv_path.name}:{stat.st_size}:{stat.st_mtime_ns}'
        existing = self.connection.execute("SELECT value FROM app_meta WHERE key = 'catalog_signature'").fetchone()
        card_count = self.connection.execute('SELECT COUNT(*) FROM cards').fetchone()[0]
        if existing and existing['value'] == signature and card_count:
            return 0
        inserted = 0
        batch = []
        required_columns = {'id', 'name', 'uri', 'set_name', 'collector_number'}
        with csv_path.open('r', encoding='utf-8-sig', newline='') as catalog_file:
            reader = csv.DictReader(catalog_file)
            if not reader.fieldnames or not required_columns.issubset(reader.fieldnames):
                raise ValueError('The CSV is missing expected Scryfall catalog columns')
            with self.connection:
                self.connection.execute('CREATE TEMP TABLE IF NOT EXISTS catalog_sync_ids (card_id TEXT PRIMARY KEY)')
                self.connection.execute('DELETE FROM catalog_sync_ids')
                for row in reader:
                    card_id = (row.get('id') or '').strip()
                    name = (row.get('name') or '').strip()
                    if not card_id or not name:
                        continue
                    batch.append((card_id, name, (row.get('display_name') or name).strip(), (row.get('oracle_id') or '').strip(), (row.get('lang') or '').strip(), self._set_code(row.get('uri') or ''), (row.get('set_name') or '').strip(), (row.get('collector_number') or '').strip(), (row.get('rarity') or '').strip(), self._as_bool(row.get('nonfoil', '')), self._as_bool(row.get('foil', '')), self._as_price(row.get('price_usd', '')), self._as_price(row.get('price_foil_usd', '')), (row.get('color_identity') or '').strip().upper()))
                    if len(batch) >= 2000:
                        self._insert_cards(batch)
                        self.connection.executemany('INSERT OR IGNORE INTO catalog_sync_ids(card_id) VALUES (?)', ((card[0],) for card in batch))
                        inserted += len(batch)
                        batch.clear()
                if batch:
                    self._insert_cards(batch)
                    self.connection.executemany('INSERT OR IGNORE INTO catalog_sync_ids(card_id) VALUES (?)', ((card[0],) for card in batch))
                    inserted += len(batch)
                # Retain printings referenced by the user's collection or decks, but
                # remove catalog-only rows that disappeared from the new snapshot.
                self.connection.execute('''
                    DELETE FROM card_rules
                    WHERE card_id IN (
                        SELECT c.card_id FROM cards c
                        WHERE NOT EXISTS (SELECT 1 FROM catalog_sync_ids s WHERE s.card_id=c.card_id)
                          AND NOT EXISTS (SELECT 1 FROM inventory i WHERE i.card_id=c.card_id)
                          AND NOT EXISTS (SELECT 1 FROM deck_cards d WHERE d.card_id=c.card_id)
                    )
                ''')
                self.connection.execute('''
                    DELETE FROM cards
                    WHERE NOT EXISTS (SELECT 1 FROM catalog_sync_ids s WHERE s.card_id=cards.card_id)
                      AND NOT EXISTS (SELECT 1 FROM inventory i WHERE i.card_id=cards.card_id)
                      AND NOT EXISTS (SELECT 1 FROM deck_cards d WHERE d.card_id=cards.card_id)
                ''')
                self.connection.execute("INSERT INTO app_meta(key, value) VALUES('catalog_signature', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (signature,))
        return inserted

    def _insert_cards(self, cards):
        self.connection.executemany('\n            INSERT INTO cards (\n                card_id, name, display_name, oracle_id, lang, set_code, set_name, collector_number, rarity,\n                nonfoil_available, foil_available, price_usd, price_foil_usd, color_identity\n            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)\n            ON CONFLICT(card_id) DO UPDATE SET\n                name = excluded.name,\n                display_name = excluded.display_name,\n                oracle_id = excluded.oracle_id,\n                lang = excluded.lang,\n                set_code = excluded.set_code,\n                set_name = excluded.set_name,\n                collector_number = excluded.collector_number,\n                rarity = excluded.rarity,\n                nonfoil_available = excluded.nonfoil_available,\n                foil_available = excluded.foil_available,\n                price_usd = excluded.price_usd,\n                price_foil_usd = excluded.price_foil_usd,\n                color_identity = excluded.color_identity\n            ', cards)

    def search_cards(self, query: str, limit: int=500, color: str='', rarity: str='', edition: str='', finish: str='', usage: str='', offset: int=0, languages=None):
        query = query.strip()
        selected_languages = None if languages is None else sorted({str(code).lower() for code in languages})
        if selected_languages == []:
            return []
        if not any((query, color, rarity, edition, finish, usage)) and selected_languages is None:
            return []
        language_clause = ''
        language_params = []
        if selected_languages is not None:
            placeholders = ','.join(('?' for _ in selected_languages))
            language_clause = f' AND lower(lang) IN ({placeholders})'
            language_params = selected_languages
        escaped = query.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        pattern = f'%{escaped}%'
        alias_targets = sorted({target for alias, target in IMPORT_NAME_ALIASES.items() if query and (query.casefold() in alias or alias in query.casefold() or query.casefold() in target.casefold())})
        fts_term = f'"{query.replace(chr(34), chr(34) * 2)}"' if self._fts_available and len(query) >= 3 else None
        if fts_term:
            name_search = 'rowid IN (SELECT rowid FROM card_name_search WHERE card_name_search MATCH ?)'
            name_params = [fts_term]
        else:
            name_search = "name LIKE ? ESCAPE '\\' COLLATE NOCASE OR display_name LIKE ? ESCAPE '\\' COLLATE NOCASE"
            name_params = [pattern, pattern]
        for target in alias_targets:
            if self._fts_available and len(target) >= 3:
                target_term = f'"{target.replace(chr(34), chr(34) * 2)}"'
                name_search += ' OR rowid IN (SELECT rowid FROM card_name_search WHERE card_name_search MATCH ?)'
                name_params.append(target_term)
            else:
                name_search += " OR name LIKE ? ESCAPE '\\' COLLATE NOCASE"
                name_params.append(f'%{target}%')
        alias_oracle_ids = set()
        for target in alias_targets:
            if self._fts_available and len(target) >= 3:
                term = f'"{target.replace(chr(34), chr(34) * 2)}"'
                alias_oracle_ids.update((row[0] for row in self.connection.execute('SELECT DISTINCT oracle_id FROM cards WHERE rowid IN (SELECT rowid FROM card_name_search WHERE card_name_search MATCH ?) AND oracle_id != \'\'', (term,))))
            else:
                alias_oracle_ids.update((row[0] for row in self.connection.execute("SELECT DISTINCT oracle_id FROM cards WHERE name LIKE ? COLLATE NOCASE AND oracle_id != ''", (f'%{target}%',))))
        if alias_oracle_ids:
            placeholders = ','.join(('?' for _ in alias_oracle_ids))
            name_search += f' OR oracle_id IN ({placeholders})'
            name_params.extend(sorted(alias_oracle_ids))
        return self.connection.execute(f"\n            SELECT * FROM cards\n            WHERE (({name_search})\n               OR set_code LIKE ? ESCAPE '\\' COLLATE NOCASE\n               OR set_name LIKE ? ESCAPE '\\' COLLATE NOCASE\n               OR collector_number LIKE ? ESCAPE '\\' COLLATE NOCASE)\n              AND (? = '' OR (? = 'C' AND color_identity = '') OR\n                   (? != 'C' AND instr(color_identity, ?) > 0))\n              AND (? = '' OR rarity = ?)\n              AND (? = '' OR instr(lower(set_code), lower(?)) > 0 OR instr(lower(set_name), lower(?)) > 0)\n              AND (? = '' OR (? = 'Normal' AND nonfoil_available = 1) OR (? = 'Foil' AND foil_available = 1))\n              AND (? = '' OR (? = 'assigned') = EXISTS(\n                  SELECT 1 FROM deck_cards d WHERE d.card_id = cards.card_id AND (? = '' OR d.finish = ?)))\n              {language_clause}\n            ORDER BY name COLLATE NOCASE, set_code, collector_number\n            LIMIT ? OFFSET ?\n            ", (*name_params, pattern, pattern, pattern, color, color, color, color, rarity, rarity, edition, edition, edition, finish, finish, finish, usage, usage, finish, finish, *language_params, limit, offset)).fetchall()

    def get_card(self, card_id: str):
        return self.connection.execute('SELECT * FROM cards WHERE card_id = ?', (card_id,)).fetchone()

    def find_import_card(self, name: str, set_code: str='', collector_number: str=''):
        candidates = self.find_import_cards(name, set_code, collector_number)
        return candidates[0] if candidates else None

    def find_import_cards(self, name: str, set_code: str='', collector_number: str='', allow_set_fallback: bool=False):
        """Find printings by full name or any face name, preserving exact printing hints."""
        name = name.strip()
        if not name:
            return []

        def sorted_rows(items):
            return sorted(items, key=lambda row: (row['set_code'].casefold(), row['collector_number'].casefold(), row['name'].casefold()))
        names = [name]
        alias = IMPORT_NAME_ALIASES.get(name.casefold())
        if alias:
            names.append(alias)
        rows = []
        for search_name in names:
            escaped = search_name.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
            rows = self.connection.execute('SELECT * FROM cards WHERE (name = ? COLLATE NOCASE OR display_name = ? COLLATE NOCASE)', (search_name, search_name)).fetchall()
            if not rows:
                prefix = f'{search_name} // '
                rows = self.connection.execute('SELECT * FROM cards WHERE (name LIKE ? COLLATE NOCASE OR display_name LIKE ? COLLATE NOCASE)', (f'{search_name} // %', f'{search_name} // %')).fetchall()
                folded_prefix = prefix.casefold()
                rows = [row for row in rows if row['name'].casefold().startswith(folded_prefix) or row['display_name'].casefold().startswith(folded_prefix)]
            if not rows:
                rows = self.connection.execute("SELECT * FROM cards WHERE (name LIKE ? ESCAPE '\\' COLLATE NOCASE OR display_name LIKE ? ESCAPE '\\' COLLATE NOCASE)", (f'% // {escaped}', f'% // {escaped}')).fetchall()
            if rows:
                break
        oracle_ids = sorted({row['oracle_id'] for row in rows if row['oracle_id']})
        if oracle_ids:
            placeholders = ','.join(('?' for _ in oracle_ids))
            rows = self.connection.execute('SELECT * FROM cards WHERE oracle_id IN (' + placeholders + ')', oracle_ids).fetchall()
        rows = sorted_rows(rows)
        if collector_number and (not set_code):
            rows = [row for row in rows if row['collector_number'].casefold() == collector_number.casefold()]
        if set_code:
            exact = [row for row in rows if row['set_code'].casefold() == set_code.casefold()]
            if exact:
                exact_number = [row for row in exact if row['collector_number'].casefold() == collector_number.casefold()]
                if not collector_number or exact_number:
                    return exact_number if collector_number else exact
                if len(exact) == 1:
                    return exact
                if allow_set_fallback:
                    return exact
            if allow_set_fallback and collector_number:
                same_number = [row for row in rows if row['collector_number'].casefold() == collector_number.casefold()]
                if len(same_number) == 1:
                    return same_number
            if not allow_set_fallback and (collector_number or len(rows) != 1):
                return []
            if allow_set_fallback and (not collector_number):
                return rows
            if collector_number:
                return []
        return rows

    def add_card(self, card_id: str, finish: str, quantity: int):
        if finish not in {'Normal', 'Foil'}:
            raise ValueError('Invalid finish')
        if type(quantity) is not int or not 1 <= quantity <= MAX_SQLITE_INTEGER:
            raise ValueError('Quantity is outside the supported range.')
        card = self.get_card(card_id)
        if not card:
            raise ValueError('The card is no longer in the catalog')
        available = card['foil_available'] if finish == 'Foil' else card['nonfoil_available']
        if not available:
            raise ValueError(f'This printing is unavailable in the {finish}')
        self.add_copy_group(card_id, finish, quantity)

    def _insert_copy_rows(self, card_id, finish, quantity, condition='Near Mint', location='', date_added=None, notes='', purchase_price=None):
        values = (card_id, finish, condition, location, date_added or date.today().isoformat(), notes, purchase_price)
        remaining = quantity
        while remaining:
            count = min(5000, remaining)
            self.connection.executemany(
                'INSERT INTO inventory_copies(card_id,finish,condition,location,date_added,notes,purchase_price) VALUES (?,?,?,?,?,?,?)',
                (values for _ in range(count)),
            )
            remaining -= count

    def _sync_inventory_group(self, card_id, finish):
        quantity = self.connection.execute(
            'SELECT COUNT(*) FROM inventory_copies WHERE card_id=? AND finish=?', (card_id, finish)
        ).fetchone()[0]
        if quantity:
            self.connection.execute('''INSERT INTO inventory(card_id,finish,quantity) VALUES (?,?,?)
                ON CONFLICT(card_id,finish) DO UPDATE SET quantity=excluded.quantity''', (card_id, finish, quantity))
        else:
            self.connection.execute('DELETE FROM inventory WHERE card_id=? AND finish=?', (card_id, finish))
            self.connection.execute('DELETE FROM inventory_profiles WHERE card_id=? AND finish=?', (card_id, finish))

    def add_copy_group(self, card_id, finish, quantity, *, condition='Near Mint', location='', date_added=None, notes='', purchase_price=None):
        if finish not in {'Normal', 'Foil'} or type(quantity) is not int or not 1 <= quantity <= MAX_SQLITE_INTEGER:
            raise ValueError('A card, quantity, or finish is invalid.')
        card = self.get_card(card_id)
        if not card or not card['foil_available' if finish == 'Foil' else 'nonfoil_available']:
            raise ValueError('The card or finish is unavailable.')
        current = self.connection.execute('SELECT quantity FROM inventory WHERE card_id=? AND finish=?', (card_id, finish)).fetchone()
        if current and quantity > MAX_SQLITE_INTEGER - current['quantity']:
            raise ValueError('The resulting inventory quantity is too large.')
        try:
            date_added = date.fromisoformat(date_added).isoformat() if date_added else date.today().isoformat()
        except (TypeError, ValueError):
            date_added = date.today().isoformat()
        if condition not in {'Near Mint', 'Lightly Played', 'Moderately Played', 'Heavily Played', 'Damaged'}:
            condition = 'Near Mint'
        with self.connection:
            self._insert_copy_rows(card_id, finish, quantity, condition, str(location or '')[:500], date_added, str(notes or '')[:2000], purchase_price)
            self._sync_inventory_group(card_id, finish)
            self.ensure_date_added(card_id, finish, date_added)

    def add_copy_records(self, entries):
        entries = list(entries)
        totals = {}
        normalized = []
        for entry in entries:
            card_id, finish = entry.get('card_id'), entry.get('finish')
            card = self.get_card(card_id) if isinstance(card_id, str) else None
            if not card or finish not in {'Normal', 'Foil'} or not card['foil_available' if finish == 'Foil' else 'nonfoil_available']:
                continue
            date_added = entry.get('date_added')
            if 'date_added' not in entry:
                date_added = date.today().isoformat()
            elif date_added:
                try:
                    date_added = date.fromisoformat(date_added).isoformat()
                except (TypeError, ValueError):
                    date_added = None
            condition = entry.get('condition', 'Near Mint')
            if condition not in {'Near Mint', 'Lightly Played', 'Moderately Played', 'Heavily Played', 'Damaged'}:
                condition = 'Near Mint'
            purchase_price = entry.get('purchase_price')
            try:
                purchase_price = float(Decimal(str(purchase_price))) if purchase_price not in ('', None) else None
                if purchase_price is not None and purchase_price < 0:
                    purchase_price = None
            except (InvalidOperation, TypeError, ValueError):
                purchase_price = None
            normalized.append((card_id, finish, condition, str(entry.get('location') or '')[:500], date_added,
                               str(entry.get('notes') or '')[:2000], purchase_price))
            key = (card_id, finish)
            totals[key] = totals.get(key, 0) + 1
        with self.connection:
            for (card_id, finish), quantity in totals.items():
                current = self.connection.execute('SELECT quantity FROM inventory WHERE card_id=? AND finish=?', (card_id, finish)).fetchone()
                if quantity > MAX_SQLITE_INTEGER - (current['quantity'] if current else 0):
                    raise ValueError('The resulting inventory quantity is too large.')
            self.connection.executemany('''INSERT INTO inventory_copies(card_id,finish,condition,location,date_added,notes,purchase_price)
                VALUES (?,?,?,?,?,?,?)''', normalized)
            for (card_id, finish), quantity in totals.items():
                self._sync_inventory_group(card_id, finish)
                earliest = min((entry[4] for entry in normalized if entry[0] == card_id and entry[1] == finish), default=None)
                if earliest:
                    self.ensure_date_added(card_id, finish, earliest)

    def ensure_date_added(self, card_id: str, finish: str, value: str | None=None):
        """Keep the first known date a printing/finish entered the inventory."""
        value = value or date.today().isoformat()
        try:
            value = date.fromisoformat(value).isoformat()
        except (TypeError, ValueError):
            value = date.today().isoformat()
        self.connection.execute('''INSERT INTO inventory_profiles(card_id,finish,date_added) VALUES (?,?,?)
            ON CONFLICT(card_id,finish) DO UPDATE SET date_added=COALESCE(NULLIF(inventory_profiles.date_added,''),excluded.date_added)''',
            (card_id, finish, value))

    def add_cards_batch(self, entries):
        """Validate and add a scanner batch in one transaction."""
        entries = list(entries)
        with self.connection:
            totals = {}
            for card_id, finish, quantity in entries:
                card = self.get_card(card_id)
                if not card or finish not in ('Normal', 'Foil') or type(quantity) is not int or not 1 <= quantity <= MAX_SQLITE_INTEGER or (not card['foil_available' if finish == 'Foil' else 'nonfoil_available']):
                    raise ValueError('A card, quantity, or finish is invalid.')
                key = (card_id, finish)
                totals[key] = totals.get(key, 0) + quantity
            for (card_id, finish), quantity in totals.items():
                existing = self.connection.execute('SELECT quantity FROM inventory WHERE card_id=? AND finish=?', (card_id, finish)).fetchone()
                if quantity > MAX_SQLITE_INTEGER - (existing['quantity'] if existing else 0):
                    raise ValueError('The resulting inventory quantity is too large.')
            for card_id, finish in totals:
                self.add_copy_group(card_id, finish, totals[(card_id, finish)])

    def adjust_card(self, card_id: str, finish: str, change: int):
        current = self.connection.execute('SELECT quantity FROM inventory WHERE card_id = ? AND finish = ?', (card_id, finish)).fetchone()
        if not current:
            return
        updated = current['quantity'] + change
        if updated > MAX_SQLITE_INTEGER:
            raise ValueError('The resulting inventory quantity is too large.')
        if updated < self.reserved_quantity(card_id, finish):
            raise ValueError('Some copies are reserved in decks. Free them first.')
        with self.connection:
            if change > 0:
                self._insert_copy_rows(card_id, finish, change)
            else:
                copy_ids = [row[0] for row in self.connection.execute('''SELECT i.copy_id FROM inventory_copies i
                    LEFT JOIN deck_copy_assignments d ON d.copy_id=i.copy_id
                    WHERE i.card_id=? AND i.finish=? AND d.copy_id IS NULL ORDER BY i.copy_id DESC LIMIT ?''',
                    (card_id, finish, -change))]
                if len(copy_ids) != -change:
                    raise ValueError('Some copies are assigned to decks. Free them first.')
                self.connection.executemany('DELETE FROM inventory_copies WHERE copy_id=?', ((copy_id,) for copy_id in copy_ids))
            self._sync_inventory_group(card_id, finish)

    def remove_card(self, card_id: str, finish: str):
        if self.reserved_quantity(card_id, finish):
            raise ValueError('Some copies are reserved in decks. Free them first.')
        with self.connection:
            self.connection.execute('DELETE FROM inventory_copies WHERE card_id=? AND finish=?', (card_id, finish))
            self._sync_inventory_group(card_id, finish)

    def change_finish(self, card_id: str, old_finish: str, new_finish: str, quantity: int):
        if old_finish not in {'Normal', 'Foil'} or new_finish not in {'Normal', 'Foil'} or old_finish == new_finish:
            raise ValueError('Invalid finishes')
        if quantity < 1:
            raise ValueError('Quantity must be greater than zero.')
        with self.connection:
            card = self.get_card(card_id)
            available = 'foil_available' if new_finish == 'Foil' else 'nonfoil_available'
            if not card or not card[available]:
                raise ValueError('The new finish is unavailable for this printing')
            row = self.connection.execute('SELECT quantity FROM inventory WHERE card_id = ? AND finish = ?', (card_id, old_finish)).fetchone()
            if not row or quantity > row['quantity']:
                raise ValueError('Not enough copies with the original finish')
            if row['quantity'] - quantity < self.reserved_quantity(card_id, old_finish):
                raise ValueError('Some copies are reserved in decks. Free them first.')
            target = self.connection.execute('SELECT quantity FROM inventory WHERE card_id=? AND finish=?', (card_id, new_finish)).fetchone()
            if quantity > MAX_SQLITE_INTEGER - (target['quantity'] if target else 0):
                raise ValueError('The resulting inventory quantity is too large.')
            copy_ids = [item[0] for item in self.connection.execute('''SELECT i.copy_id FROM inventory_copies i
                LEFT JOIN deck_copy_assignments d ON d.copy_id=i.copy_id
                WHERE i.card_id=? AND i.finish=? AND d.copy_id IS NULL ORDER BY i.copy_id LIMIT ?''', (card_id, old_finish, quantity))]
            if len(copy_ids) != quantity:
                raise ValueError('There are not enough unassigned copies to change finish.')
            self.connection.executemany('UPDATE inventory_copies SET finish=? WHERE copy_id=?', ((new_finish, copy_id) for copy_id in copy_ids))
            self._sync_inventory_group(card_id, old_finish)
            self._sync_inventory_group(card_id, new_finish)

    def replace_inventory_printing(self, old_card_id: str, finish: str, new_card_id: str):
        """Correct an inventory printing and keep physical deck assignments linked."""
        if finish not in {'Normal', 'Foil'}:
            raise ValueError('Invalid finish')
        if old_card_id == new_card_id:
            return 0
        old_card = self.get_card(old_card_id)
        new_card = self.get_card(new_card_id)
        if not old_card or not new_card:
            raise ValueError('The selected printing was not found')
        available = 'foil_available' if finish == 'Foil' else 'nonfoil_available'
        if not new_card[available]:
            raise ValueError('The new finish is unavailable for that printing')
        old_row = self.connection.execute('SELECT quantity FROM inventory WHERE card_id=? AND finish=?', (old_card_id, finish)).fetchone()
        if not old_row:
            raise ValueError('The collection row no longer exists')
        quantity = old_row['quantity']
        with self.connection:
            target = self.connection.execute('SELECT quantity FROM inventory WHERE card_id=? AND finish=?', (new_card_id, finish)).fetchone()
            if quantity > MAX_SQLITE_INTEGER - (target['quantity'] if target else 0):
                raise ValueError('The resulting inventory quantity is too large.')
            assignments = self.connection.execute('SELECT * FROM deck_cards WHERE card_id=? AND finish=? AND proxy=0', (old_card_id, finish)).fetchall()
            for assignment in assignments:
                self.connection.execute('INSERT INTO deck_cards(deck_id, card_id, finish, section, proxy, quantity)\n                       VALUES (?, ?, ?, ?, 0, ?)\n                       ON CONFLICT(deck_id, card_id, finish, section, proxy)\n                       DO UPDATE SET quantity=quantity+excluded.quantity', (assignment['deck_id'], new_card_id, finish, assignment['section'], assignment['quantity']))
            self.connection.execute('DELETE FROM deck_cards WHERE card_id=? AND finish=? AND proxy=0', (old_card_id, finish))
            self.connection.execute('UPDATE inventory_copies SET card_id=? WHERE card_id=? AND finish=?', (new_card_id, old_card_id, finish))
            self._sync_inventory_group(old_card_id, finish)
            self._sync_inventory_group(new_card_id, finish)
        return quantity

    def reserved_quantity(self, card_id: str, finish: str) -> int:
        return self.connection.execute('''SELECT COALESCE(SUM(dc.quantity), 0) FROM deck_cards dc
            JOIN decks d ON d.id=dc.deck_id WHERE dc.card_id=? AND dc.finish=? AND dc.proxy=0 AND d.active=1''',
            (card_id, finish)).fetchone()[0]

    def inventory(self):
        return self.connection.execute("""
            SELECT i.card_id, i.finish, i.quantity, c.name, c.display_name, c.oracle_id, c.lang, c.set_code, c.set_name,
                   c.collector_number, c.color_identity, c.rarity,
                   CASE WHEN COUNT(DISTINCT x.location) > 1 THEN 'Multiple' ELSE COALESCE(MAX(x.location), '') END AS location,
                   CASE WHEN COUNT(DISTINCT x.condition) > 1 THEN 'Multiple' ELSE COALESCE(MAX(x.condition), '') END AS condition,
                   '' AS notes, COALESCE(MIN(NULLIF(x.date_added, '')), '') AS date_added,
                   CASE WHEN i.finish = 'Foil' THEN c.price_foil_usd ELSE c.price_usd END AS unit_price
            FROM inventory i JOIN cards c ON c.card_id=i.card_id
            LEFT JOIN inventory_copies x ON x.card_id=i.card_id AND x.finish=i.finish
            GROUP BY i.card_id,i.finish,i.quantity,c.card_id
            ORDER BY c.name COLLATE NOCASE,c.set_code,c.collector_number,i.finish
        """).fetchall()

    def copies(self, card_id=None, finish=None):
        where = []
        params = []
        if card_id is not None:
            where.append('i.card_id=?')
            params.append(card_id)
        if finish is not None:
            where.append('i.finish=?')
            params.append(finish)
        clause = ' WHERE ' + ' AND '.join(where) if where else ''
        return self.connection.execute(f'''SELECT i.copy_id,i.card_id,i.finish,i.condition,i.location,i.date_added,i.notes,i.purchase_price,
                c.name,c.display_name,c.oracle_id,c.lang,c.set_code,c.set_name,c.collector_number,c.color_identity,c.rarity,
                CASE WHEN i.finish='Foil' THEN c.price_foil_usd ELSE c.price_usd END AS unit_price,
                COALESCE(k.name,'') AS assigned_deck,COALESCE(a.section,'') AS assigned_section,
                CASE WHEN a.copy_id IS NULL THEN '—' ELSE k.name END AS deck_usage,
                1 AS quantity
            FROM inventory_copies i JOIN cards c ON c.card_id=i.card_id
            LEFT JOIN deck_copy_assignments a ON a.copy_id=i.copy_id
            LEFT JOIN decks k ON k.id=a.deck_id
            {clause}
            ORDER BY c.name COLLATE NOCASE,c.set_code,c.collector_number,i.finish,i.copy_id''', params).fetchall()

    def update_copy_details(self, copy_id, *, condition, location, date_added, notes, purchase_price=None):
        allowed = {'Near Mint', 'Lightly Played', 'Moderately Played', 'Heavily Played', 'Damaged'}
        if condition not in allowed:
            raise ValueError('Invalid card condition.')
        if date_added:
            try:
                date_added = date.fromisoformat(date_added.strip()).isoformat()
            except (TypeError, ValueError, AttributeError) as error:
                raise ValueError('Enter a valid date in YYYY-MM-DD format.') from error
        else:
            date_added = None
        if purchase_price in ('', None):
            purchase_price = None
        else:
            try:
                purchase_price = float(Decimal(str(purchase_price)))
            except (InvalidOperation, ValueError, TypeError) as error:
                raise ValueError('Purchase price must be a number.') from error
            if purchase_price < 0:
                raise ValueError('Purchase price cannot be negative.')
        with self.connection:
            cursor = self.connection.execute('''UPDATE inventory_copies SET condition=?,location=?,date_added=?,notes=?,purchase_price=?
                WHERE copy_id=?''', (condition, str(location or '')[:500], date_added, str(notes or '')[:2000], purchase_price, copy_id))
            if not cursor.rowcount:
                raise ValueError('The physical copy no longer exists.')

    def delete_copy(self, copy_id):
        row = self.connection.execute('SELECT card_id,finish FROM inventory_copies WHERE copy_id=?', (copy_id,)).fetchone()
        if not row:
            raise ValueError('The physical copy no longer exists.')
        if self.connection.execute('SELECT 1 FROM deck_copy_assignments WHERE copy_id=?', (copy_id,)).fetchone():
            raise ValueError('This copy is assigned to a deck. Remove it from that deck first.')
        with self.connection:
            self.connection.execute('DELETE FROM inventory_copies WHERE copy_id=?', (copy_id,))
            self._sync_inventory_group(row['card_id'], row['finish'])

    def close(self):
        self.connection.close()

def parse_import_details(line: str, mtga: bool):
    import re
    line = line.strip()
    if line.startswith('//') or line.startswith('#'):
        return None
    section_prefix = re.match('^(commander|sideboard|mainboard|deck)\\s*:\\s*(.+)$', line, re.IGNORECASE)
    if section_prefix:
        line = section_prefix.group(2).strip()
    match = re.match('^\\s*(\\d+)\\s*(?:x|×)?\\s+(.+?)\\s*$', line, re.IGNORECASE)
    if not match and line:
        match = re.match('^(.+?)\\s*$', line)
        quantity, name = (1, match.group(1).strip())
    elif match:
        if int(match.group(1)) < 1:
            return None
        quantity, name = (int(match.group(1)), match.group(2).strip())
    else:
        return None
    set_code = collector_number = ''
    finish = ''
    if re.search('\\s+(?:\\(F\\)|\\*F\\*)\\s*$', name, flags=re.IGNORECASE):
        finish = 'Foil'
        name = re.sub('\\s+(?:\\(F\\)|\\*F\\*)\\s*$', '', name, flags=re.IGNORECASE)
    name = re.sub('\\s+\\[[^\\]]*[a-z][^\\]]*\\]\\s*$', '', name)
    bracketed = re.search('\\s+\\[([A-Z0-9_-]{2,8})\\](?:\\s+#?(\\S+))?\\s*$', name)
    if bracketed and (bracketed.group(2) or bracketed.group(1) == bracketed.group(1).upper()):
        set_code = bracketed.group(1).upper()
        collector_number = bracketed.group(2) or ''
        name = name[:bracketed.start()].strip()
    else:
        legacy = re.search('\\s+\\(([A-Z0-9_-]{2,8})\\)(?:\\s+#?(\\S+))?\\s*$', name)
        if legacy:
            set_code = legacy.group(1).upper()
            collector_number = legacy.group(2) or ''
            name = name[:legacy.start()].strip()
    angle_tags = re.findall('<([^<>]*)>', name)
    for tag in angle_tags:
        value = tag.strip()
        if not collector_number and re.fullmatch('[0-9]+[a-zA-Z*]?', value):
            collector_number = value
    name = re.sub('\\s*<[^<>]*>\\s*', ' ', name).strip()
    return (quantity, name, set_code, collector_number, finish)

def parse_import_line(line: str, mtga: bool):
    details = parse_import_details(line, mtga)
    return details[:4] if details else None

def import_collection(store: CollectionStore, source: str):
    import re
    if len(source) > 25 * 1024 * 1024:
        raise ValueError('The import file is larger than the supported 25 MB limit.')
    lines = [line.strip() for line in source.splitlines() if line.strip()]
    mtga = any((line.lower() == 'deck' or re.search('^\\d+(?:x)?\\s+.+(?:\\s\\([^)]+\\)|\\s\\[[^]]+\\])', line, re.IGNORECASE) for line in lines))
    grouped = {}
    unmatched = []
    for line in lines:
        if line.lower() in {'deck', 'sideboard', 'mainboard', 'commander'}:
            continue
        parsed = parse_import_details(line, mtga)
        if not parsed:
            unmatched.append(line)
            continue
        quantity, name, set_code, number, requested_finish = parsed
        card = store.find_import_card(name, set_code, number)
        if not card:
            unmatched.append(line)
            continue
        if requested_finish:
            finish = requested_finish if card['foil_available'] else ''
        else:
            finish = 'Normal' if card['nonfoil_available'] else 'Foil' if card['foil_available'] else ''
        if not finish:
            unmatched.append(line)
            continue
        key = (card['card_id'], finish)
        grouped[key] = grouped.get(key, 0) + quantity
        if grouped[key] > MAX_SQLITE_INTEGER:
            raise ValueError(f'The imported quantity for {name} is too large.')
    with store.connection:
        for (card_id, finish), quantity in grouped.items():
            store.add_copy_group(card_id, finish, quantity)
    return (sum(grouped.values()), unmatched, 'MTGA' if mtga else 'Texto plano')

def export_plain_text(rows, output_path: Path):
    with output_path.open('w', encoding='utf-8', newline='\n') as output_file:
        for row in rows:
            output_file.write(f'{row['quantity']} {row['name']}\n')

def export_mtga(rows, output_path: Path):
    grouped = {}
    for row in rows:
        key = (row['name'], row['set_code'], row['collector_number'])
        grouped[key] = grouped.get(key, 0) + row['quantity']
    with output_path.open('w', encoding='utf-8', newline='\n') as output_file:
        output_file.write('Deck\n')
        for (name, set_code, collector_number), quantity in grouped.items():
            line = f'{quantity} {name}'
            if set_code and collector_number:
                line += f' ({set_code}) {collector_number}'
            output_file.write(line + '\n')
