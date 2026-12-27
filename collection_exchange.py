"""Versioned, lossless exchange of the inventory fields supported by the app."""
import json
from pathlib import Path
from collection_store import MAX_SQLITE_INTEGER, CollectionStore
FORMAT = 'mtg-collection-tracker'
VERSION = 1

def collection_document(store: CollectionStore) -> dict:
    cards = []
    for row in store.inventory():
        cards.append({'card_id': row['card_id'], 'name': row['name'], 'set_code': row['set_code'], 'collector_number': row['collector_number'], 'rarity': row['rarity'], 'color_identity': row['color_identity'], 'finish': row['finish'], 'quantity': row['quantity']})
    return {'format': FORMAT, 'version': VERSION, 'cards': cards}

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
    grouped = {}
    skipped = []
    for number, entry in enumerate(cards, start=1):
        if not isinstance(entry, dict):
            skipped.append(f'Entrada {number}: invalid format')
            continue
        card_id, finish, quantity = (entry.get('card_id'), entry.get('finish'), entry.get('quantity'))
        label = str(entry.get('name') or f'Entrada {number}')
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
        if grouped[key] > MAX_SQLITE_INTEGER:
            grouped[key] -= quantity
            skipped.append(f'{label}: quantity is too large')
    with store.connection:
        for (card_id, finish), quantity in grouped.items():
            existing = store.connection.execute('SELECT quantity FROM inventory WHERE card_id=? AND finish=?', (card_id, finish)).fetchone()
            if quantity > MAX_SQLITE_INTEGER - (existing['quantity'] if existing else 0):
                raise ValueError('The resulting inventory quantity is too large.')
            store.connection.execute('INSERT INTO inventory(card_id, finish, quantity) VALUES (?, ?, ?)\n                ON CONFLICT(card_id, finish) DO UPDATE SET quantity = quantity + excluded.quantity', (card_id, finish, quantity))
    return (sum(grouped.values()), skipped)
