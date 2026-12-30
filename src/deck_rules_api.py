"""Fetch Scryfall rules for selected deck cards in batches of at most 75."""
from threading import Event
import requests
from network_status import tracked_request
from main import SCRYFALL_HEADERS
FIELDS = ('id', 'name', 'oracle_id', 'type_line', 'oracle_text', 'color_identity', 'legalities', 'keywords', 'cmc', 'card_faces', 'mana_cost', 'produced_mana', 'all_parts')

def fetch_rules(card_ids: list[str], cancel: Event) -> list[dict]:
    result = []
    for offset in range(0, len(card_ids), 75):
        if cancel.is_set():
            break
        batch = card_ids[offset:offset + 75]
        with tracked_request(requests.post, 'https://api.scryfall.com/cards/collection', json={'identifiers': [{'id': card_id} for card_id in batch]}, headers=SCRYFALL_HEADERS, timeout=(5, 40), cancel=cancel) as response:
            response.raise_for_status()
            for card in response.json().get('data', []):
                result.append({key: card[key] for key in FIELDS if key in card})
    return result
