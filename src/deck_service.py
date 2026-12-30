"""Deck allocation and format validation. All quantities refer to physical printings."""
import json
import re
import time
from dataclasses import dataclass
from collection_store import CollectionStore, IMPORT_NAME_ALIASES

@dataclass(frozen=True)
class Format:
    label: str
    legality: str
    minimum: int = 60
    exact: bool = False
    copies: int | None = 4
    sideboard: int | None = 15
    commander: bool = False
    brawl: bool = False
FORMATS = {'standard': Format('Standard', 'standard'), 'modern': Format('Modern', 'modern'), 'pioneer': Format('Pioneer', 'pioneer'), 'legacy': Format('Legacy', 'legacy'), 'vintage': Format('Vintage', 'vintage'), 'pauper': Format('Pauper', 'pauper'), 'historic': Format('Historic', 'historic'), 'commander': Format('Commander', 'commander', 100, True, 1, 0, True), 'brawl': Format('Standard Brawl', 'standardbrawl', 60, True, 1, 0, True, True), 'historicbrawl': Format('Historic Brawl', 'historicbrawl', 100, True, 1, 0, True, True), 'draft': Format('Draft', '', 40, False, None, None), 'sealed': Format('Sealed', '', 40, False, None, None)}
SECTIONS = {'main': 'Main', 'commander': 'Commander', 'sideboard': 'Sideboard'}

class DeckStore:

    def __init__(self, store: CollectionStore):
        self.store = store
        self.db = store.connection

    def decks(self):
        return self.db.execute('SELECT * FROM decks ORDER BY name COLLATE NOCASE, id').fetchall()

    def deck(self, deck_id):
        return self.db.execute('SELECT * FROM decks WHERE id = ?', (deck_id,)).fetchone()

    def save_deck(self, name, format_key, notes='', deck_id=None):
        name = name.strip()
        if not name or format_key not in FORMATS:
            raise ValueError('Invalid name or format')
        with self.db:
            if deck_id is None:
                cursor = self.db.execute('INSERT INTO decks(name,format,notes) VALUES (?,?,?)', (name, format_key, notes))
                return cursor.lastrowid
            self.db.execute('UPDATE decks SET name=?,format=?,notes=? WHERE id=?', (name, format_key, notes, deck_id))
        return deck_id

    def create_deck_from_plan(self, name, format_key, notes, entries, active=True):
        """Create a deck and its planned rows atomically."""
        name = name.strip()
        if not name or format_key not in FORMATS:
            raise ValueError('Invalid name or format')
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            normalized = []
            physical_totals = {}
            for card_id, finish, section, quantity, proxy in entries:
                card = self.store.get_card(card_id)
                if not card or finish not in ('Normal', 'Foil') or section not in SECTIONS:
                    raise ValueError('A deck entry has an invalid printing, finish, or section.')
                if type(quantity) is not int or quantity < 1 or type(proxy) is not bool:
                    raise ValueError('A deck entry has an invalid quantity or proxy flag.')
                if not proxy:
                    if not card['foil_available' if finish == 'Foil' else 'nonfoil_available']:
                        raise ValueError('Finish unavailable for this printing')
                    key = (card_id, finish)
                    physical_totals[key] = physical_totals.get(key, 0) + quantity
                normalized.append((card_id, finish, section, int(proxy), quantity))
            for key, quantity in physical_totals.items():
                if active:
                    if quantity > self.available(*key):
                        raise ValueError('Not enough available copies to import the complete deck.')
                else:
                    stock = self.db.execute('SELECT quantity FROM inventory WHERE card_id=? AND finish=?', key).fetchone()
                    if not stock or quantity > stock['quantity']:
                        raise ValueError('The inactive deck requests more physical copies than exist in the collection.')
            cursor = self.db.execute('INSERT INTO decks(name,format,notes,active) VALUES (?,?,?,?)', (name, format_key, notes, int(active)))
            deck_id = cursor.lastrowid
            for card_id, finish, section, proxy, quantity in normalized:
                self.db.execute('''
                    INSERT INTO deck_cards(deck_id, card_id, finish, section, proxy, quantity)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(deck_id, card_id, finish, section, proxy)
                    DO UPDATE SET quantity=quantity+excluded.quantity
                ''', (deck_id, card_id, finish, section, proxy, quantity))
            self.sync_copy_assignments()
        return deck_id

    def delete_deck(self, deck_id):
        with self.db:
            self.db.execute('DELETE FROM deck_cards WHERE deck_id=?', (deck_id,))
            self.db.execute('DELETE FROM decks WHERE id=?', (deck_id,))

    def activation_conflicts(self, deck_id):
        """Return physical shortages and active decks that currently use these printings."""
        wanted = {}
        for row in self.db.execute('SELECT card_id,finish,SUM(quantity) AS quantity FROM deck_cards WHERE deck_id=? AND proxy=0 GROUP BY card_id,finish', (deck_id,)):
            wanted[(row['card_id'], row['finish'])] = row['quantity']
        shortages = []
        blockers = {}
        for (card_id, finish), quantity in wanted.items():
            inventory = self.db.execute('SELECT quantity FROM inventory WHERE card_id=? AND finish=?', (card_id, finish)).fetchone()
            stock = inventory['quantity'] if inventory else 0
            card = self.store.get_card(card_id)
            if stock < quantity:
                shortages.append({'card_id': card_id, 'name': (card['display_name'] or card['name']) if card else card_id,
                                  'finish': finish, 'required': quantity, 'owned': stock})
            else:
                reserved = self.db.execute('''SELECT COALESCE(SUM(dc.quantity),0) FROM deck_cards dc
                    JOIN decks d ON d.id=dc.deck_id WHERE d.active=1 AND d.id!=? AND dc.card_id=? AND dc.finish=? AND dc.proxy=0''',
                    (deck_id, card_id, finish)).fetchone()[0]
                if stock - reserved < quantity:
                    for row in self.db.execute('''SELECT DISTINCT d.id,d.name FROM decks d JOIN deck_cards dc ON dc.deck_id=d.id
                        WHERE d.active=1 AND d.id!=? AND dc.card_id=? AND dc.finish=? AND dc.proxy=0''', (deck_id, card_id, finish)):
                        blockers[row['id']] = row['name']
        return {'shortages': shortages, 'blockers': blockers}

    def set_active(self, deck_id, active, deactivate_conflicts=False):
        if not self.deck(deck_id):
            raise ValueError('Deck does not exist.')
        if not active:
            with self.db:
                self.db.execute('UPDATE decks SET active=0 WHERE id=?', (deck_id,))
                self.sync_copy_assignments()
            return {'shortages': [], 'blockers': {}}
        conflicts = self.activation_conflicts(deck_id)
        if conflicts['shortages'] or (conflicts['blockers'] and not deactivate_conflicts):
            return conflicts
        with self.db:
            if conflicts['blockers']:
                ids = tuple(conflicts['blockers'])
                placeholders = ','.join('?' for _ in ids)
                self.db.execute(f'UPDATE decks SET active=0 WHERE id IN ({placeholders})', ids)
            self.db.execute('UPDATE decks SET active=1 WHERE id=?', (deck_id,))
            self.sync_copy_assignments()
        return conflicts

    def can_keep_physical(self, deck_id, card_id, finish, quantity):
        inventory = self.db.execute('SELECT quantity FROM inventory WHERE card_id=? AND finish=?', (card_id, finish)).fetchone()
        owned = inventory['quantity'] if inventory else 0
        current = self.db.execute('''SELECT COALESCE(SUM(quantity),0) FROM deck_cards
            WHERE deck_id=? AND card_id=? AND finish=? AND proxy=0''', (deck_id, card_id, finish)).fetchone()[0]
        return current + quantity <= owned

    def can_import_inactive(self, plan, missing):
        wanted = {}
        for card_id, finish, _section, quantity, _proxy in (*plan, *missing):
            key = (card_id, finish)
            wanted[key] = wanted.get(key, 0) + quantity
        for key, quantity in wanted.items():
            row = self.db.execute('SELECT quantity FROM inventory WHERE card_id=? AND finish=?', key).fetchone()
            if not row or quantity > row['quantity']:
                return False
        return True

    def keep_physical_and_deactivate(self, deck_id, card_id, finish, section, quantity):
        deck = self.deck(deck_id)
        card = self.store.get_card(card_id)
        if not deck or not card or finish not in ('Normal', 'Foil') or section not in SECTIONS or quantity < 1:
            raise ValueError('Invalid deck card request.')
        if not card['foil_available' if finish == 'Foil' else 'nonfoil_available']:
            raise ValueError('Finish unavailable for this printing')
        with self.db:
            self.db.execute('UPDATE decks SET active=0 WHERE id=?', (deck_id,))
            if not self.can_keep_physical(deck_id, card_id, finish, quantity):
                raise ValueError('The collection does not contain enough physical copies to keep this deck entry.')
            self.db.execute('''INSERT INTO deck_cards(deck_id,card_id,finish,section,proxy,quantity) VALUES (?,?,?,?,0,?)
                ON CONFLICT(deck_id,card_id,finish,section,proxy) DO UPDATE SET quantity=quantity+excluded.quantity''',
                (deck_id, card_id, finish, section, quantity))
            self.sync_copy_assignments()

    def sync_copy_assignments(self):
        """Keep stable physical copy IDs aligned with aggregate physical deck rows."""
        desired = {
            (row['deck_id'], row['card_id'], row['finish'], row['section']): row['quantity']
            for row in self.db.execute('''SELECT dc.deck_id,dc.card_id,dc.finish,dc.section,SUM(dc.quantity) AS quantity
                FROM deck_cards dc JOIN decks d ON d.id=dc.deck_id WHERE dc.proxy=0 AND d.active=1
                GROUP BY dc.deck_id,dc.card_id,dc.finish,dc.section''')
        }
        existing = {}
        for row in self.db.execute('''SELECT a.copy_id,a.deck_id,i.card_id,i.finish,a.section FROM deck_copy_assignments a
            JOIN inventory_copies i ON i.copy_id=a.copy_id ORDER BY a.copy_id'''):
            group = (row['deck_id'], row['card_id'], row['finish'])
            existing.setdefault(group, {}).setdefault(row['section'], []).append(row['copy_id'])
        groups = set(existing) | {(deck_id, card_id, finish) for deck_id, card_id, finish, _section in desired}
        for group in groups:
            deck_id, card_id, finish = group
            old_sections = existing.get(group, {})
            wanted_by_section = {section: desired.get((deck_id, card_id, finish, section), 0) for section in ('main', 'commander', 'sideboard')}
            kept = {}
            excess = []
            for section, ids in old_sections.items():
                wanted = wanted_by_section.get(section, 0)
                kept[section] = ids[:wanted]
                excess.extend(ids[wanted:])
            deficits = {section: max(0, wanted - len(kept.get(section, ()))) for section, wanted in wanted_by_section.items()}
            for section, missing in deficits.items():
                for _ in range(min(missing, len(excess))):
                    copy_id = excess.pop(0)
                    self.db.execute('UPDATE deck_copy_assignments SET section=? WHERE copy_id=?', (section, copy_id))
                    kept.setdefault(section, []).append(copy_id)
            if excess:
                self.db.executemany('DELETE FROM deck_copy_assignments WHERE copy_id=?', ((copy_id,) for copy_id in excess))
        for key, wanted in desired.items():
            deck_id, card_id, finish, section = key
            assigned = self.db.execute('''SELECT COUNT(*) FROM deck_copy_assignments a JOIN inventory_copies i ON i.copy_id=a.copy_id
                WHERE a.deck_id=? AND i.card_id=? AND i.finish=? AND a.section=?''', key).fetchone()[0]
            missing = wanted - assigned
            if missing <= 0:
                continue
            copies = [row[0] for row in self.db.execute('''SELECT i.copy_id FROM inventory_copies i
                WHERE i.card_id=? AND i.finish=? AND NOT EXISTS (SELECT 1 FROM deck_copy_assignments a WHERE a.copy_id=i.copy_id)
                ORDER BY i.copy_id LIMIT ?''', (card_id, finish, missing))]
            if len(copies) != missing:
                raise ValueError('The deck assignment has no matching unassigned physical copies.')
            self.db.executemany('INSERT INTO deck_copy_assignments(copy_id,deck_id,section) VALUES (?,?,?)',
                                ((copy_id, deck_id, section) for copy_id in copies))

    def cards(self, deck_id):
        return self.db.execute("SELECT d.*, c.name, c.display_name, c.oracle_id, c.lang, c.set_code, c.set_name, c.collector_number, c.rarity, c.color_identity,\n                      c.nonfoil_available, c.foil_available, r.payload\n               FROM deck_cards d JOIN cards c ON c.card_id=d.card_id\n               LEFT JOIN card_rules r ON r.card_id=d.card_id\n               WHERE d.deck_id=? ORDER BY CASE d.section WHEN 'commander' THEN 0 WHEN 'main' THEN 1 ELSE 2 END,\n               c.name COLLATE NOCASE", (deck_id,)).fetchall()

    def total_value(self, deck_id):
        """Estimated market value from known prices and each printing's finish."""
        row = self.db.execute("SELECT SUM(d.quantity * CASE WHEN d.finish='Foil' THEN c.price_foil_usd ELSE c.price_usd END),\n                      COUNT(CASE WHEN (CASE WHEN d.finish='Foil' THEN c.price_foil_usd ELSE c.price_usd END) IS NOT NULL\n                                 THEN 1 END)\n               FROM deck_cards d JOIN cards c ON c.card_id=d.card_id WHERE d.deck_id=?", (deck_id,)).fetchone()
        return row[0] if row and row[1] else None

    def available(self, card_id, finish):
        row = self.db.execute('SELECT quantity FROM inventory WHERE card_id=? AND finish=?', (card_id, finish)).fetchone()
        return max(0, (row[0] if row else 0) - self.store.reserved_quantity(card_id, finish))

    def clear_inventory(self):
        """Remove physical collection copies while retaining deck entries as proxies."""
        total = self.db.execute('SELECT COALESCE(SUM(quantity), 0) FROM inventory').fetchone()[0]
        with self.db:
            assigned = self.db.execute('SELECT * FROM deck_cards WHERE proxy=0').fetchall()
            for row in assigned:
                proxy = self.db.execute('SELECT quantity FROM deck_cards WHERE deck_id=? AND card_id=? AND finish=?\n                       AND section=? AND proxy=1', (row['deck_id'], row['card_id'], row['finish'], row['section'])).fetchone()
                if proxy:
                    self.db.execute('UPDATE deck_cards SET quantity=quantity+? WHERE deck_id=? AND card_id=?\n                           AND finish=? AND section=? AND proxy=1', (row['quantity'], row['deck_id'], row['card_id'], row['finish'], row['section']))
                    self.db.execute('DELETE FROM deck_cards WHERE deck_id=? AND card_id=? AND finish=?\n                           AND section=? AND proxy=0', (row['deck_id'], row['card_id'], row['finish'], row['section']))
                else:
                    self.db.execute('UPDATE deck_cards SET proxy=1 WHERE deck_id=? AND card_id=? AND finish=?\n                           AND section=? AND proxy=0', (row['deck_id'], row['card_id'], row['finish'], row['section']))
            self.db.execute('DELETE FROM inventory')
            self.db.execute('DELETE FROM inventory_profiles')
            self.db.execute('DELETE FROM inventory_copies')
        return total

    def replace_card(self, deck_id, row, card_id, finish, quantity):
        """Replace deck copies with a compatible physical printing from inventory."""
        if finish not in ('Normal', 'Foil') or quantity < 1 or quantity > row['quantity']:
            raise ValueError('Invalid finish or quantity')
        if row['card_id'] == card_id and row['finish'] == finish:
            raise ValueError('Choose another printing to make this change')
        old_card, new_card = (self.store.get_card(row['card_id']), self.store.get_card(card_id))
        if not old_card or not new_card:
            raise ValueError('One of the printings was not found')
        if old_card['oracle_id'] and new_card['oracle_id'] and (old_card['oracle_id'] != new_card['oracle_id']):
            raise ValueError('The selected printing is not compatible with this card')
        field = 'foil_available' if finish == 'Foil' else 'nonfoil_available'
        if not new_card[field]:
            raise ValueError('That finish is unavailable for the selected printing')
        key = self.key(row)
        with self.db:
            current = self.db.execute('SELECT quantity FROM deck_cards WHERE deck_id=? AND card_id=? AND finish=? AND section=? AND proxy=?', key).fetchone()
            if not current or quantity > current['quantity']:
                raise ValueError('The deck row changed while it was open')
            inventory = self.db.execute('SELECT quantity FROM inventory WHERE card_id=? AND finish=?', (card_id, finish)).fetchone()
            reserved = self.store.reserved_quantity(card_id, finish)
            if not inventory or inventory['quantity'] - reserved < quantity:
                raise ValueError('There are no longer enough available collection copies.')
            if quantity == current['quantity']:
                self.db.execute('DELETE FROM deck_cards WHERE deck_id=? AND card_id=? AND finish=? AND section=? AND proxy=?', key)
            else:
                self.db.execute('UPDATE deck_cards SET quantity=quantity-? WHERE deck_id=? AND card_id=? AND finish=? AND section=? AND proxy=?', (quantity, *key))
            self.db.execute('INSERT INTO deck_cards(deck_id, card_id, finish, section, proxy, quantity)\n                   VALUES (?, ?, ?, ?, 0, ?)\n                   ON CONFLICT(deck_id, card_id, finish, section, proxy)\n                   DO UPDATE SET quantity=quantity+excluded.quantity', (deck_id, card_id, finish, row['section'], quantity))
            self.sync_copy_assignments()

    def placements(self, card_id, finish, exclude_deck=None):
        return self.db.execute('SELECT d.*, k.name AS deck_name FROM deck_cards d JOIN decks k ON k.id=d.deck_id\n               WHERE d.card_id=? AND d.finish=? AND d.proxy=0 AND k.active=1 AND (? IS NULL OR d.deck_id != ?)\n               ORDER BY k.name, d.section', (card_id, finish, exclude_deck, exclude_deck)).fetchall()

    def transfer(self, source_key, target_id, section, quantity):
        """Move reserved physical copies between decks in a single transaction."""
        source_id, card_id, finish, old_section, proxy = source_key
        if proxy or source_id == target_id or section not in SECTIONS or (quantity < 1) or (not self.deck(target_id)):
            raise ValueError('Invalid transfer')
        with self.db:
            row = self.db.execute('SELECT quantity FROM deck_cards WHERE deck_id=? AND card_id=? AND finish=? AND section=? AND proxy=?', source_key).fetchone()
            if not row or row[0] < quantity:
                raise ValueError('The copy is no longer available in the source deck')
            if row[0] == quantity:
                self.db.execute('DELETE FROM deck_cards WHERE deck_id=? AND card_id=? AND finish=? AND section=? AND proxy=?', source_key)
            else:
                self.db.execute('UPDATE deck_cards SET quantity=quantity-? WHERE deck_id=? AND card_id=? AND finish=? AND section=? AND proxy=?', (quantity, *source_key))
            self.db.execute('INSERT INTO deck_cards(deck_id,card_id,finish,section,proxy,quantity) VALUES (?,?,?,?,0,?)\n                   ON CONFLICT(deck_id,card_id,finish,section,proxy) DO UPDATE SET quantity=quantity+excluded.quantity', (target_id, card_id, finish, section, quantity))
            self.sync_copy_assignments()

    def usage(self):
        rows = self.db.execute('SELECT d.card_id, d.finish, d.quantity, d.proxy, k.name FROM deck_cards d\n               JOIN decks k ON k.id=d.deck_id ORDER BY k.name').fetchall()
        result = {}
        for r in rows:
            key = (r['card_id'], r['finish'])
            result.setdefault(key, []).append((r['name'], r['quantity'], bool(r['proxy'])))
        return result

    def add(self, deck_id, card_id, finish, section, quantity, proxy=False):
        deck = self.deck(deck_id)
        if not deck or not self.store.get_card(card_id):
            raise ValueError('Deck or printing does not exist')
        if finish not in ('Normal', 'Foil') or section not in SECTIONS or quantity < 1:
            raise ValueError('Invalid finish, section, or quantity')
        card = self.store.get_card(card_id)
        if not proxy:
            if not card['foil_available' if finish == 'Foil' else 'nonfoil_available']:
                raise ValueError('Finish unavailable for this printing')
            if deck['active']:
                if quantity > self.available(card_id, finish):
                    raise ValueError('Not enough available copies')
            elif not self.can_keep_physical(deck_id, card_id, finish, quantity):
                raise ValueError('The inactive deck requests more physical copies than exist in the collection.')
        with self.db:
            self.db.execute('INSERT INTO deck_cards(deck_id,card_id,finish,section,proxy,quantity) VALUES (?,?,?,?,?,?)\n                ON CONFLICT(deck_id,card_id,finish,section,proxy) DO UPDATE SET quantity=quantity+excluded.quantity', (deck_id, card_id, finish, section, int(proxy), quantity))
            self.sync_copy_assignments()

    @staticmethod
    def key(row):
        return (row['deck_id'], row['card_id'], row['finish'], row['section'], row['proxy'])

    def remove(self, key, quantity):
        row = self.db.execute('SELECT quantity FROM deck_cards WHERE deck_id=? AND card_id=? AND finish=? AND section=? AND proxy=?', key).fetchone()
        if not row or quantity < 1 or quantity > row[0]:
            raise ValueError('Invalid quantity')
        with self.db:
            if quantity == row[0]:
                self.db.execute('DELETE FROM deck_cards WHERE deck_id=? AND card_id=? AND finish=? AND section=? AND proxy=?', key)
            else:
                self.db.execute('UPDATE deck_cards SET quantity=quantity-? WHERE deck_id=? AND card_id=? AND finish=? AND section=? AND proxy=?', (quantity, *key))
            self.sync_copy_assignments()

    def move(self, row, section, quantity=None):
        if section not in SECTIONS:
            raise ValueError('Invalid section')
        if section == row['section']:
            return
        quantity = row['quantity'] if quantity is None else quantity
        if quantity < 1 or quantity > row['quantity']:
            raise ValueError('Invalid quantity')
        with self.db:
            if quantity == row['quantity']:
                self.db.execute('DELETE FROM deck_cards WHERE deck_id=? AND card_id=? AND finish=? AND section=? AND proxy=?', self.key(row))
            else:
                self.db.execute('UPDATE deck_cards SET quantity=quantity-? WHERE deck_id=? AND card_id=? AND finish=? AND section=? AND proxy=?', (quantity, *self.key(row)))
            self.db.execute('INSERT INTO deck_cards(deck_id,card_id,finish,section,proxy,quantity) VALUES (?,?,?,?,?,?)\n                ON CONFLICT(deck_id,card_id,finish,section,proxy) DO UPDATE SET quantity=quantity+excluded.quantity', (row['deck_id'], row['card_id'], row['finish'], section, row['proxy'], quantity))
            self.sync_copy_assignments()

    def reconcile(self):
        """Replace proxies with matching free physical copies, oldest deck first."""
        rows = self.db.execute('''SELECT dc.* FROM deck_cards dc JOIN decks d ON d.id=dc.deck_id
            WHERE dc.proxy=1 AND d.active=1 ORDER BY dc.deck_id, dc.section, dc.card_id''').fetchall()
        changed = False
        with self.db:
            for row in rows:
                qty = min(row['quantity'], self.available(row['card_id'], row['finish']))
                if not qty:
                    continue
                changed = True
                self.db.execute('INSERT INTO deck_cards(deck_id,card_id,finish,section,proxy,quantity) VALUES (?,?,?,?,0,?)\n                    ON CONFLICT(deck_id,card_id,finish,section,proxy) DO UPDATE SET quantity=quantity+excluded.quantity', (row['deck_id'], row['card_id'], row['finish'], row['section'], qty))
                key = self.key(row)
                if qty == row['quantity']:
                    self.db.execute('DELETE FROM deck_cards WHERE deck_id=? AND card_id=? AND finish=? AND section=? AND proxy=?', key)
                else:
                    self.db.execute('UPDATE deck_cards SET quantity=quantity-? WHERE deck_id=? AND card_id=? AND finish=? AND section=? AND proxy=?', (qty, *key))
            self.sync_copy_assignments()
        return changed

    def save_rules(self, cards):
        with self.db:
            for card in cards:
                payload = dict(card)
                payload['_fetched_at'] = time.time()
                self.db.execute('INSERT INTO card_rules(card_id,payload) VALUES (?,?) ON CONFLICT(card_id) DO UPDATE SET payload=excluded.payload', (card['id'], json.dumps(payload)))

    def missing_rules(self, deck_id, max_age=86400):
        missing = []
        for row in self.cards(deck_id):
            if row['card_id'] in missing:
                continue
            payload = json.loads(row['payload']) if row['payload'] else {}
            if time.time() - payload.get('_fetched_at', 0) > max_age:
                missing.append(row['card_id'])
        return missing

    def compatible_inventory(self, entries):
        """Return owned, unreserved printings that can satisfy each imported card line."""
        owned = self.store.inventory()
        reserved = {(row['card_id'], row['finish']): row['quantity'] for row in self.db.execute('''SELECT dc.card_id,dc.finish,SUM(dc.quantity) AS quantity
            FROM deck_cards dc JOIN decks d ON d.id=dc.deck_id WHERE dc.proxy=0 AND d.active=1 GROUP BY dc.card_id,dc.finish''')}
        by_name = {}
        by_oracle = {}
        for row in owned:
            if row['oracle_id']:
                by_oracle.setdefault(row['oracle_id'], []).append(row)
            full_names = {str(row['name'] or ''), str(row['display_name'] or '')}
            face_names = set(full_names)
            for full_name in tuple(full_names):
                face_names.update((part.strip() for part in full_name.split(' // ')))
            for alias, canonical in IMPORT_NAME_ALIASES.items():
                canonical_names = {canonical.casefold(), *(part.strip().casefold() for part in canonical.split(' // '))}
                if any((name.casefold() in canonical_names for name in face_names)):
                    face_names.add(alias)
            for name in face_names:
                if name:
                    by_name.setdefault(name.casefold(), []).append(row)
        choices = {}
        for index, entry in enumerate(entries):
            if not isinstance(entry.get('name'), str):
                continue
            name = entry['name'].strip()
            search_names = [name]
            alias = IMPORT_NAME_ALIASES.get(name.casefold())
            if alias:
                search_names.append(alias)
            cards = []
            seen_rows = set()
            for search_name in search_names:
                for row in by_name.get(search_name.casefold(), ()):
                    key = (row['card_id'], row['finish'])
                    if key not in seen_rows:
                        cards.append(row)
                        seen_rows.add(key)
            oracle_id = entry.get('oracle_id')
            if oracle_id:
                for row in by_oracle.get(oracle_id, ()):
                    key = (row['card_id'], row['finish'])
                    if key not in seen_rows:
                        cards.append(row)
                        seen_rows.add(key)
            hint = entry.get('set_code', '').casefold()
            cards.sort(key=lambda card: (card['set_code'].casefold() != hint if hint else False, card['set_code'].casefold(), card['collector_number'].casefold()))
            requested = entry.get('finish')
            options = []
            for card in cards:
                finish = card['finish']
                if requested and finish != requested:
                    continue
                free = max(0, card['quantity'] - reserved.get((card['card_id'], finish), 0))
                if free:
                    options.append({'card_id': card['card_id'], 'name': card['name'], 'display_name': card['display_name'] or card['name'], 'set_code': card['set_code'], 'collector_number': card['collector_number'], 'lang': card['lang'], 'finish': finish, 'free': free})
            if options:
                choices[index] = options
        return choices

    def plan_import(self, entries, flexible=False, preferred_printings=None, compatible_options=None):
        """Allocate free copies without changing inventory or creating a deck."""
        preferred_printings = preferred_printings or {}
        compatible_options = compatible_options if compatible_options is not None else self.compatible_inventory(entries) if flexible else {}
        plan, missing, unknown, remaining = ([], [], [], {})
        for index, entry in enumerate(entries):
            qty, section = (entry.get('quantity'), entry.get('section', 'main'))
            finish = entry.get('finish', 'Normal')
            if type(qty) is not int or qty < 1 or section not in SECTIONS or (finish not in ('Normal', 'Foil')):
                unknown.append(str(entry.get('name') or entry.get('card_id') or 'Invalid entry'))
                continue
            if not flexible and (not isinstance(entry.get('card_id'), str)):
                unknown.append('Invalid identifier')
                continue
            if flexible:
                options = compatible_options.get(index, [])
                candidates = []
                preferred = preferred_printings.get(index)
                if preferred:
                    preferred_id, preferred_finish = preferred
                    preferred_card = self.store.get_card(preferred_id)
                    if preferred_card:
                        candidates.append(preferred_card)
                    finish = preferred_finish
                candidate_ids = []
                if preferred:
                    candidate_ids.append(preferred[0])
                candidate_ids.extend((option['card_id'] for option in options))
                candidate_ids = list(dict.fromkeys(candidate_ids))
                candidates.extend((self.store.get_card(card_id) for card_id in candidate_ids if card_id != (preferred[0] if preferred else None)))
                if not candidates:
                    candidates = self.store.find_import_cards(entry.get('name', ''))
                if not preferred:
                    hint = entry.get('set_code', '').casefold()
                    candidates.sort(key=lambda card: (card['set_code'].casefold() != hint if hint else False, card['set_code'].casefold(), card['collector_number'].casefold()))
            else:
                card = self.store.get_card(entry.get('card_id', ''))
                candidates = [card] if card else []
            if not candidates:
                unknown.append(str(entry.get('name') or entry.get('card_id') or 'Invalid entry'))
                continue
            left = qty
            fallback = None
            for card in candidates:
                if flexible:
                    supported = [f for f, available in (('Normal', card['nonfoil_available']), ('Foil', card['foil_available'])) if available]
                    requested = preferred_printings.get(index, (None, entry.get('finish')))[1]
                    finishes = [requested] if requested in supported else [] if requested else supported
                else:
                    finishes = [finish]
                if not finishes:
                    continue
                if fallback is None:
                    fallback = (card['card_id'], finishes[0])
                for candidate_finish in finishes:
                    key = (card['card_id'], candidate_finish)
                    free = remaining.setdefault(key, self.available(*key))
                    physical = min(free, left)
                    remaining[key] -= physical
                    if physical:
                        plan.append((*key, section, physical, False))
                        left -= physical
                if not left:
                    break
            if left and fallback:
                missing.append((*fallback, section, left, True))
            elif left:
                unknown.append(str(entry.get('name') or entry.get('card_id')))
        return (plan, missing, unknown)

def _rules(row):
    return json.loads(row['payload']) if row['payload'] else {}

def _text(card):
    return card.get('oracle_text') or '\n'.join((f.get('oracle_text') or '' for f in card.get('card_faces', [])))

def _type(card):
    return card.get('type_line') or ' // '.join((f.get('type_line', '') for f in card.get('card_faces', [])))

def _commander_eligible(card, brawl):
    line, text = (_type(card), _text(card))
    if 'can be your commander' in text.lower():
        return True
    normalized = line.casefold()
    return 'legendary' in normalized and ('creature' in normalized or (brawl and 'planeswalker' in normalized))

def _pair_ok(cards):
    if len(cards) != 2:
        return False
    a, b = cards
    ta, tb = (_text(a).lower(), _text(b).lower())
    if 'friends forever' in ta and 'friends forever' in tb:
        return True
    if 'choose a background' in ta and 'Background' in _type(b) or ('choose a background' in tb and 'Background' in _type(a)):
        return True
    if "doctor's companion" in ta and 'Time Lord Doctor' in _type(b) or ("doctor's companion" in tb and 'Time Lord Doctor' in _type(a)):
        return True
    na, nb = (a.get('name', '').lower(), b.get('name', '').lower())
    if f'partner with {nb}' in ta and f'partner with {na}' in tb:
        return True
    return all(('Partner' in c.get('keywords', []) and 'partner with' not in _text(c).lower() and ('friends forever' not in _text(c).lower()) for c in cards))

def _copy_limit(card, default):
    line = _type(card)
    if default is None or ('Basic' in line.split() and 'Land' in line):
        return None
    text = _text(card).lower()
    if 'any number of cards named' in text:
        return None
    match = re.search('up to (\\w+) cards named', text)
    if match:
        words = {'seven': 7, 'nine': 9}
        number = words.get(match.group(1))
        if number is None and match.group(1).isdigit():
            number = int(match.group(1))
        if number:
            return number
    return default

def validate_deck(format_key, rows):
    """Return (errors, warnings). Missing metadata never counts as a legal card."""
    fmt = FORMATS[format_key]
    errors, warnings = ([], [])
    if format_key in ('draft', 'sealed'):
        warnings.append('Deck size is checked, but the event card pool is not verified.')
    main = sum((r['quantity'] for r in rows if r['section'] in ('main', 'commander')))
    side = sum((r['quantity'] for r in rows if r['section'] == 'sideboard'))
    if main < fmt.minimum or (fmt.exact and main != fmt.minimum):
        errors.append(f'Main deck and command zone: {main}/{fmt.minimum}' + (' exact.' if fmt.exact else ' minimum.'))
    if fmt.sideboard is not None and side > fmt.sideboard:
        errors.append(f'Sideboard: {side} cards; maximum is {fmt.sideboard}.')
    commanders = [r for r in rows if r['section'] == 'commander']
    if not fmt.commander and commanders:
        errors.append('This format has no command zone.')
    if fmt.commander:
        count = sum((r['quantity'] for r in commanders))
        if count not in (1, 2) or len(commanders) != count:
            errors.append('Choose one commander, or two if their abilities allow them to share the command zone.')
        known = [_rules(r) for r in commanders]
        if count == 2 and fmt.brawl:
            errors.append('Brawl allows only one commander.')
        if 0 < count <= 2 and (not all(known)):
            errors.append('Commanders cannot be validated: rules data is missing. Update the rules while online.')
        elif known and all(known):
            if count == 1 and (not _commander_eligible(known[0], fmt.brawl)):
                errors.append('The selected commander does not meet the card type requirements.')
            if count == 2 and (not fmt.brawl) and (not _pair_ok(known)):
                errors.append('The two cards are not a valid commander pair.')
            if count == 2 and (not fmt.brawl) and _pair_ok(known):
                for card in known:
                    if not _commander_eligible(card, False) and 'Background' not in _type(card):
                        errors.append(f'{card.get('name', 'Card')}: cannot be a commander.')
    commander_colors = set()
    for row in commanders:
        commander_colors.update(_rules(row).get('color_identity', row['color_identity'] or ''))
    grouped = {}
    missing = set()
    for row in rows:
        card = _rules(row)
        name = row['name']
        if not card:
            missing.add(name)
        elif fmt.legality:
            legalities = card.get('legalities') or {}
            legality = legalities.get(fmt.legality, 'unknown')
            if legality == 'unknown' and fmt.legality == 'standardbrawl':
                legality = legalities.get('brawl', 'unknown')
            if legality == 'unknown':
                missing.add(name)
            elif legality not in ('legal', 'restricted'):
                status = {'banned': 'banned', 'not_legal': 'not legal'}.get(legality, legality)
                errors.append(f'{name}: {status} en {fmt.label}.')
        if fmt.commander and commanders and all((_rules(c) for c in commanders)) and card:
            if not set(card.get('color_identity', [])).issubset(commander_colors):
                errors.append(f"{name}: its color identity is outside the commander's color identity.")
        key = card.get('oracle_id') or name.casefold()
        if key not in grouped:
            grouped[key] = [name, 0, card]
        grouped[key][1] += row['quantity']
    for name, qty, card in grouped.values():
        if not card:
            continue
        limit = _copy_limit(card, fmt.copies)
        if fmt.legality == 'vintage' and (card.get('legalities') or {}).get('vintage') == 'restricted':
            limit = 1
        if limit is not None and qty > limit:
            errors.append(f'{name}: {qty} copies; maximum {limit} across the main deck, command zone, and sideboard.')
    if missing:
        warnings.append('Missing rules data for ' + ', '.join(sorted(missing)) + '. Connect and update the rules.')
    if any((r['proxy'] for r in rows)):
        warnings.append('The deck contains proxy cards without an assigned physical copy.')
    return (list(dict.fromkeys(errors)), warnings)
