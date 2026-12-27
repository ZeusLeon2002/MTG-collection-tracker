"""Fetch card images on demand, reusing the highest cached resolution."""
from pathlib import Path
from threading import Event
from typing import Literal
from urllib.parse import urlparse
from uuid import UUID
import requests
from network_status import tracked_request
from image_cache import read_cached_face, read_cached_image, store_cached_face, store_cached_image
from main import SCRYFALL_HEADERS
MAX_IMAGE_BYTES = 5000000

def load_preview(card_id: str, cache_dir: Path, cancelled: Event, size: Literal['small', 'normal', 'large']='normal') -> bytes | None:
    card_id = str(UUID(card_id))
    if cancelled.is_set():
        return None
    cached = read_cached_image(cache_dir, card_id, size)
    if cached is not None:
        return cached
    with tracked_request(requests.get, f'https://api.scryfall.com/cards/{card_id}', headers=SCRYFALL_HEADERS, timeout=(5, 20), cancel=cancelled) as response:
        response.raise_for_status()
        card = response.json()
    uris = card.get('image_uris') or next((face['image_uris'] for face in card.get('card_faces', []) if face.get('image_uris')), {})
    if size == 'large':
        url = uris.get('display') or uris.get('large')
    elif size == 'small':
        url = uris.get('thumb') or uris.get('small') or uris.get('grid') or uris.get('normal')
    else:
        url = uris.get('grid') or uris.get('normal') or uris.get('jpeg')
    if not url:
        raise ValueError('Scryfall does not provide the requested image size')
    parsed = urlparse(url)
    if parsed.scheme != 'https' or parsed.hostname not in {'cards.scryfall.io', 'c1.scryfall.com'} or parsed.username or parsed.password:
        raise ValueError('Image unavailable for this printing')
    data = bytearray()
    with tracked_request(requests.get, url, headers=SCRYFALL_HEADERS, timeout=(5, 30), stream=True, cancel=cancelled) as response:
        response.raise_for_status()
        for chunk in response.iter_content(65536):
            if cancelled.is_set():
                return None
            data.extend(chunk)
            if len(data) > MAX_IMAGE_BYTES:
                raise ValueError('Image exceeds the 5 MB limit')
    if cancelled.is_set():
        return None
    return store_cached_image(cache_dir, card_id, size, bytes(data))

def load_second_face(card_id: str, cache_dir: Path, cancelled: Event, size: Literal['small', 'normal', 'large']='large') -> bytes | None:
    """Load and cache a double-faced card's back image, if it has one."""
    card_id = str(UUID(card_id))
    if cancelled.is_set():
        return None
    cached = read_cached_face(cache_dir, card_id, 2, size)
    if cached is not None:
        return cached
    with tracked_request(requests.get, f'https://api.scryfall.com/cards/{card_id}', headers=SCRYFALL_HEADERS, timeout=(5, 20), cancel=cancelled) as response:
        response.raise_for_status()
        card = response.json()
    faces = card.get('card_faces') or []
    if len(faces) < 2:
        return None
    uris = faces[1].get('image_uris') or {}
    url = uris.get('display') or uris.get('large') if size == 'large' else uris.get('grid') or uris.get('normal') or uris.get('jpeg')
    if not url:
        raise ValueError('Scryfall does not provide a back-face image')
    parsed = urlparse(url)
    if parsed.scheme != 'https' or parsed.hostname not in {'cards.scryfall.io', 'c1.scryfall.com'} or parsed.username or parsed.password:
        raise ValueError('Image unavailable for this printing')
    data = bytearray()
    with tracked_request(requests.get, url, headers=SCRYFALL_HEADERS, timeout=(5, 30), stream=True, cancel=cancelled) as response:
        response.raise_for_status()
        for chunk in response.iter_content(65536):
            if cancelled.is_set():
                return None
            data.extend(chunk)
            if len(data) > MAX_IMAGE_BYTES:
                raise ValueError('Image exceeds the 5 MB limit')
    if cancelled.is_set():
        return None
    return store_cached_face(cache_dir, card_id, 2, size, bytes(data))
