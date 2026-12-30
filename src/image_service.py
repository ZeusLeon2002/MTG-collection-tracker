"""Fetch card images on demand, reusing the highest cached resolution."""
import io
import tempfile
from pathlib import Path
from threading import Event
from typing import Literal
from urllib.parse import urlparse
from uuid import UUID
import requests
from PIL import Image
from network_status import tracked_request
from image_cache import read_cached_face, read_cached_image, store_cached_face, store_cached_image
from main import SCRYFALL_HEADERS
MAX_IMAGE_BYTES = 5000000
STANDARD_CARD_BACK_URL = 'https://cards.scryfall.io/back.png'

def load_standard_card_back(cache_dir: Path, cancelled: Event) -> bytes | None:
    """Load Scryfall's shared standard card reverse and keep one local copy."""
    cache_path = cache_dir / 'scryfall-card-back.png'
    try:
        cached = cache_path.read_bytes()
        with Image.open(io.BytesIO(cached)) as image:
            if image.width * image.height <= 25_000_000:
                image.verify()
                return cached
    except (OSError, ValueError, Image.DecompressionBombError):
        pass
    if cancelled.is_set():
        return None
    data = bytearray()
    with tracked_request(requests.get, STANDARD_CARD_BACK_URL, headers=SCRYFALL_HEADERS,
                         timeout=(5, 30), stream=True, cancel=cancelled) as response:
        response.raise_for_status()
        for chunk in response.iter_content(65536):
            if cancelled.is_set():
                return None
            data.extend(chunk)
            if len(data) > MAX_IMAGE_BYTES:
                raise ValueError('Scryfall card-back image exceeds the 5 MB limit')
    if cancelled.is_set():
        return None
    result = bytes(data)
    with Image.open(io.BytesIO(result)) as image:
        if image.width < 1 or image.height < 1 or image.width * image.height > 25_000_000:
            raise ValueError('Scryfall card-back image dimensions are unsupported')
        image.verify()
    cache_dir.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=cache_dir, suffix='.part', delete=False) as file:
            temporary = Path(file.name)
            file.write(result)
        temporary.replace(cache_path)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
    return result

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
