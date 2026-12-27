"""Progressive card-image cache. Higher resolutions replace lower ones."""
import io
import tempfile
import threading
from pathlib import Path
from typing import Literal
from uuid import UUID
from PIL import Image
ImageSize = Literal['small', 'normal', 'large']
_LOCK = threading.RLock()
_EXTENSIONS = {'JPEG': 'jpg', 'WEBP': 'webp', 'PNG': 'png'}
_MAX_PIXELS = 25_000_000

def _validate_image(image):
    if image.width < 1 or image.height < 1 or image.width * image.height > _MAX_PIXELS:
        raise ValueError('Image dimensions exceed the supported limit')

def _paths(folder: Path, card_id: str, size: ImageSize) -> list[Path]:
    prefix = card_id if size == 'normal' else f'{card_id}.{size}'
    return [folder / f'{prefix}.{ext}' for ext in _EXTENSIONS.values()]

def _remove_lower(folder: Path, card_id: str, size: ImageSize, keep: Path) -> None:
    sizes: tuple[ImageSize, ...] = ('small', 'normal', 'large') if size == 'large' else ('small', 'normal') if size == 'normal' else ()
    for lower in sizes:
        for path in _paths(folder, card_id, lower):
            if path != keep:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass

def read_cached_image(folder: Path, card_id: str, size: ImageSize) -> bytes | None:
    card_id = str(UUID(card_id))
    sizes: tuple[ImageSize, ...] = ('large', 'normal', 'small') if size == 'small' else ('large', 'normal') if size == 'normal' else (size,)
    with _LOCK:
        for candidate in sizes:
            for path in _paths(folder, card_id, candidate):
                try:
                    data = path.read_bytes()
                    with Image.open(io.BytesIO(data)) as image:
                        _validate_image(image)
                        if candidate == 'normal' and image.size == (146, 204):
                            if size == 'small':
                                image.load()
                                return data
                            continue
                        image.load()
                except (OSError, ValueError, Image.DecompressionBombError):
                    continue
                if candidate != 'small':
                    _remove_lower(folder, card_id, candidate, path)
                return data
    return None

def has_cached_image(folder: Path, card_id: str) -> bool:
    try:
        card_id = str(UUID(card_id))
    except (ValueError, TypeError, AttributeError):
        return False
    with _LOCK:
        return any((path.is_file() for size in ('large', 'normal', 'small') for path in _paths(folder, card_id, size)))

def compact_cache(folder: Path) -> None:
    """Remove lower-resolution copies only when a valid large image exists."""
    for path in folder.glob('*.large.*'):
        try:
            card_id = str(UUID(path.name.split('.large.', 1)[0]))
        except (ValueError, IndexError):
            continue
        if any((p.is_file() for size in ('normal', 'small') for p in _paths(folder, card_id, size))):
            read_cached_image(folder, card_id, 'large')

def store_cached_image(folder: Path, card_id: str, size: ImageSize, data: bytes) -> bytes:
    card_id = str(UUID(card_id))
    with Image.open(io.BytesIO(data)) as image:
        _validate_image(image)
        extension = _EXTENSIONS.get(image.format or '')
        if not extension:
            raise ValueError('Unsupported image format')
        image.load()
    folder.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        cached = read_cached_image(folder, card_id, 'large' if size == 'large' else 'normal')
        if cached is not None:
            return cached
        prefix = card_id if size == 'normal' else f'{card_id}.{size}'
        target = folder / f'{prefix}.{extension}'
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=folder, suffix='.part', delete=False) as file:
                temporary = Path(file.name)
                file.write(data)
            temporary.replace(target)
            if size != 'small':
                _remove_lower(folder, card_id, size, target)
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)
    return data

def _face_path(folder: Path, card_id: str, face: int, size: ImageSize):
    prefix = f'{card_id}.face{face}' if size == 'normal' else f'{card_id}.face{face}.{size}'
    return [folder / f'{prefix}.{ext}' for ext in _EXTENSIONS.values()]

def read_cached_face(folder: Path, card_id: str, face: int, size: ImageSize) -> bytes | None:
    card_id = str(UUID(card_id))
    with _LOCK:
        for path in _face_path(folder, card_id, face, size):
            try:
                data = path.read_bytes()
                with Image.open(io.BytesIO(data)) as image:
                    _validate_image(image)
                    image.load()
                return data
            except (OSError, ValueError, Image.DecompressionBombError):
                continue
    return None

def store_cached_face(folder: Path, card_id: str, face: int, size: ImageSize, data: bytes) -> bytes:
    card_id = str(UUID(card_id))
    with Image.open(io.BytesIO(data)) as image:
        _validate_image(image)
        extension = _EXTENSIONS.get(image.format or '')
        if not extension:
            raise ValueError('Unsupported image format')
        image.load()
    folder.mkdir(parents=True, exist_ok=True)
    target = _face_path(folder, card_id, face, size)[list(_EXTENSIONS.values()).index(extension)]
    temporary = None
    with _LOCK:
        cached = read_cached_face(folder, card_id, face, size)
        if cached is not None:
            return cached
        try:
            with tempfile.NamedTemporaryFile(dir=folder, suffix='.part', delete=False) as file:
                temporary = Path(file.name)
                file.write(data)
            temporary.replace(target)
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)
    return data
