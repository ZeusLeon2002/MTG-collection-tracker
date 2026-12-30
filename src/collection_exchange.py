"""Versioned, lossless exchange of the inventory fields supported by the app."""
import json
from pathlib import Path
from collection_store import MAX_SQLITE_INTEGER, CollectionStore
FORMAT = 'mtg-collection-tracker'
VERSION = 1

def collection_document(store: CollectionStore) -> dict:
    cards = []
    for row in store.inventory():
        cards.append({'card_id': row['card_id'], 'name': row['name'], 'set_code': row['set_code'], 'collector_number': row['collector_number'], 'rarity': row['rarity'], 'color_identity': row['color_identity'], 'finish': row['finish'], 'quantity': row['quantity'], 'location': row['location'], 'condition': row['condition'], 'notes': row['notes'], 'date_added': row['date_added']})
    copies = [
        {key: row[key] for key in ('card_id', 'finish', 'condition', 'location', 'date_added', 'notes', 'purchase_price')}
        for row in store.copies()
    ]
    wishlist = [dict(row) for row in store.connection.execute('SELECT card_id, quantity, notes FROM wishlist')]
    return {'format': FORMAT, 'version': VERSION, 'cards': cards, 'copies': copies, 'wishlist': wishlist}

def export_collection_text(store: CollectionStore) -> str:
    return json.dumps(collection_document(store), ensure_ascii=False, indent=2) + '\n'

def export_collection(store: CollectionStore, path: Path) -> None:
    path.write_text(export_collection_text(store), encoding='utf-8')

def import_collection_file(store: CollectionStore, path: Path) -> tuple[int, list[str]]:
    if path.stat().st_size > 25 * 1024 * 1024:
        raise ValueError('The import file is larger than the supported 25 MB limit.')
    return import_collection_text(store, path.read_text(encoding='utf-8-sig'))

def import_collection_text(store: CollectionStore, source: str) -> tuple[int, list[str]]:
    if len(source) > 25 * 1024 * 1024:
        raise ValueError('The import file is larger than the supported 25 MB limit.')
    document = json.loads(source)
    if not isinstance(document, dict) or document.get('format') != FORMAT:
        raise ValueError('The file does not belong to MTG Collection Tracker.')
    if type(document.get('version')) is not int or document['version'] != VERSION:
        raise ValueError('Unsupported file version')
    cards = document.get('cards')
    if not isinstance(cards, list):
        raise ValueError('The file does not contain a card list.')
    if len(cards) > 250_000:
        raise ValueError('The file contains more than 250,000 inventory rows.')
    skipped = []
    copies = document.get('copies')
    if copies is not None:
        if not isinstance(copies, list) or len(copies) > 500_000:
            raise ValueError('The copy list is invalid or exceeds 500,000 physical copies.')
        records = []
        totals = {}
        for number, entry in enumerate(copies, start=1):
            if not isinstance(entry, dict):
                skipped.append(f'Entry {number}: invalid format')
                continue
            card_id, finish = entry.get('card_id'), entry.get('finish')
            label = str(entry.get('name') or f'Entry {number}')
            card = store.get_card(card_id) if isinstance(card_id, str) else None
            available = 'foil_available' if finish == 'Foil' else 'nonfoil_available'
            if not card or finish not in ('Normal', 'Foil') or not card[available]:
                skipped.append(f'{label}: printing or finish unavailable')
                continue
            key = (card_id, finish)
            totals[key] = totals.get(key, 0) + 1
            records.append({key: entry.get(key) for key in ('condition', 'location', 'date_added', 'notes', 'purchase_price')} | {'card_id': card_id, 'finish': finish})
        if any(quantity > MAX_SQLITE_INTEGER for quantity in totals.values()):
            raise ValueError('The resulting inventory quantity is too large.')
        with store.connection:
            store.add_copy_records(records)
            _import_wishlist(store, document)
        return (len(records), skipped)

    grouped = {}
    profiles = {}
    for number, entry in enumerate(cards, start=1):
        if not isinstance(entry, dict):
            skipped.append(f'Entry {number}: invalid format')
            continue
        card_id, finish, quantity = (entry.get('card_id'), entry.get('finish'), entry.get('quantity'))
        label = str(entry.get('name') or f'Entry {number}')
        if not isinstance(card_id, str) or not card_id or finish not in ('Normal', 'Foil') or (type(quantity) is not int) or not 1 <= quantity <= MAX_SQLITE_INTEGER:
            skipped.append(f'{label}: invalid data')
            continue
        card = store.get_card(card_id)
        available = 'foil_available' if finish == 'Foil' else 'nonfoil_available'
        if not card or not card[available]:
            skipped.append(f'{label}: printing or finish unavailable')
            continue
        key = (card_id, finish)
        grouped[key] = grouped.get(key, 0) + quantity
        profiles[key] = (str(entry.get('location') or ''), str(entry.get('condition') or 'Near Mint'), str(entry.get('notes') or ''), entry.get('date_added'))
        if grouped[key] > MAX_SQLITE_INTEGER:
            grouped[key] -= quantity
            skipped.append(f'{label}: quantity is too large')
    with store.connection:
        for (card_id, finish), quantity in grouped.items():
            location, condition, notes, date_added = profiles[(card_id, finish)]
            store.add_copy_group(card_id, finish, quantity, location=location, condition=condition, notes=notes, date_added=date_added)
        _import_wishlist(store, document)
    return (sum(grouped.values()), skipped)


def _import_wishlist(store, document):
    wishlist = document.get('wishlist', [])
    if isinstance(wishlist, list):
        for entry in wishlist[:250_000]:
            if not isinstance(entry, dict):
                continue
            card_id, quantity = entry.get('card_id'), entry.get('quantity', 1)
            if isinstance(card_id, str) and store.get_card(card_id) and type(quantity) is int and 1 <= quantity <= MAX_SQLITE_INTEGER:
                store.connection.execute('''INSERT INTO wishlist(card_id,quantity,notes) VALUES (?,?,?)
                    ON CONFLICT(card_id) DO UPDATE SET quantity=excluded.quantity,notes=excluded.notes''', (card_id, quantity, str(entry.get('notes') or '')[:2000]))
