import gzip
import csv
import io
import json
import logging
import os
import tempfile
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime, timezone
from pathlib import Path
from threading import Event
from typing import Iterable, Literal, overload
from urllib.parse import urlparse
from uuid import UUID
import requests
from network_status import NetworkUnavailable, tracked_request
from download_progress import activity
from http_transport import RequestCancelled, ServiceRestricted, pooled_get
from card import Card
from image_cache import has_cached_image, store_cached_image
from i18n import tr
SCRYFALL_HEADERS = {'User-Agent': 'MTG-collection-tracker/1.0', 'Accept': 'application/json;q=0.9,*/*;q=0.8'}
METADATA_URL = 'https://api.scryfall.com/bulk-data/all-cards'
MAX_IMAGE_BYTES = 5000000
logger = logging.getLogger(__name__)

def get_bulk_metadata(force=False):
    with tracked_request(requests.get, METADATA_URL, headers=SCRYFALL_HEADERS, timeout=(5, 30), force=force) as response:
        response.raise_for_status()
        return response.json()

def _updated_at(metadata: dict) -> datetime:
    return datetime.fromisoformat(metadata['updated_at'].replace('Z', '+00:00')).astimezone(timezone.utc)

def _catalog_timestamp(path: Path):
    prefixes = ('mtg_card_data_all_', 'mtg_card_data_')
    prefix = next((value for value in prefixes if path.stem.startswith(value)), None)
    if prefix is None:
        return None
    try:
        return datetime.strptime(path.stem[len(prefix):], '%Y-%m-%d_%H-%M-%S').replace(tzinfo=timezone.utc)
    except ValueError:
        return None

def catalog_files(directory: Path):
    """Prefer the complete all-language catalog, falling back to legacy catalogs offline."""
    complete = list(directory.glob('mtg_card_data_all_*.csv'))
    return complete or list(directory.glob('mtg_card_data_*.csv'))

def _catalog_has_digital_names(path: Path) -> bool:
    try:
        with path.open('r', encoding='utf-8-sig', newline='') as stream:
            header = next(csv.reader(stream), [])
        return 'flavor_name' in header
    except (OSError, UnicodeError, csv.Error):
        return False

def _is_trusted_download_uri(uri: str) -> bool:
    try:
        parsed_uri = urlparse(uri)
        port = parsed_uri.port
    except (TypeError, ValueError):
        return False
    return parsed_uri.scheme == 'https' and parsed_uri.hostname == 'data.scryfall.io' and (port in (None, 443)) and (parsed_uri.username is None) and (parsed_uri.password is None)

def get_default_cards(metadata: dict | None=None):
    """
    Queries Scryfall' REST API (https://scryfall.com/docs/api) for current lists of magic cards.

    :return (list, str): A list of current cards in the Scryfall database and the date last updated
    """
    response_json = metadata if metadata is not None else get_bulk_metadata()
    download_uri = response_json['jsonl_download_uri']
    if not _is_trusted_download_uri(download_uri):
        raise ValueError('Scryfall returned an unexpected bulk download URL')
    updated_at = _updated_at(response_json)
    date = updated_at.strftime('%Y-%m-%d_%H-%M-%S')
    with tracked_request(requests.get, download_uri, headers=SCRYFALL_HEADERS, timeout=(5, 120), stream=True) as card_response:
        card_response.raise_for_status()
        with gzip.GzipFile(fileobj=card_response.raw) as compressed_data:
            with io.TextIOWrapper(compressed_data, encoding='utf-8') as jsonl_data:
                cards = [Card(json.loads(line)) for line in jsonl_data if line.strip()]
    return (cards, date)

def update_catalog(force: bool=False, output_dir: Path | None=None) -> tuple[Path, int, bool]:
    if output_dir is None:
        output_dir = Path(__file__).resolve().parent / 'price_data'
    metadata = get_bulk_metadata()
    remote_timestamp = _updated_at(metadata).replace(microsecond=0)
    local_catalogs = [(path, _catalog_timestamp(path)) for path in output_dir.glob('mtg_card_data_all_*.csv')]
    local_catalogs = [(path, timestamp) for path, timestamp in local_catalogs if timestamp is not None]
    if local_catalogs:
        latest_path, latest_timestamp = max(local_catalogs, key=lambda item: item[1])
        if not force and latest_timestamp >= remote_timestamp and _catalog_has_digital_names(latest_path):
            return (latest_path, 0, False)
    date = _updated_at(metadata).strftime('%Y-%m-%d_%H-%M-%S')
    output_path, count = write_cards_csv(iter_default_cards(metadata), date, output_dir, return_count=True)
    _prune_catalog_snapshots(output_dir, keep=2)
    return (output_path, count, True)

def _prune_catalog_snapshots(directory: Path, keep: int=2) -> None:
    """Retain the current catalog and one previous snapshot for rollback."""
    snapshots = [(path, _catalog_timestamp(path)) for path in directory.glob('mtg_card_data_all_*.csv')]
    snapshots = [(path, timestamp) for path, timestamp in snapshots if timestamp is not None]
    snapshots.sort(key=lambda item: item[1], reverse=True)
    for path, _ in snapshots[max(1, keep):]:
        try:
            path.unlink()
        except OSError:
            logger.warning('Could not remove old catalog snapshot %s', path, exc_info=True)

def iter_default_cards(metadata: dict):
    download_uri = metadata['jsonl_download_uri']
    if not _is_trusted_download_uri(download_uri):
        raise ValueError('Scryfall returned an unexpected bulk download URL')
    with tracked_request(requests.get, download_uri, headers=SCRYFALL_HEADERS, timeout=(5, 120), stream=True) as response:
        response.raise_for_status()
        with gzip.GzipFile(fileobj=response.raw) as compressed:
            with io.TextIOWrapper(compressed, encoding='utf-8') as lines:
                for line in lines:
                    if line.strip():
                        yield Card(json.loads(line))

def _small_image_uri(record: dict) -> str | None:
    image_uris = record.get('image_uris')
    if not image_uris:
        image_uris = next((face.get('image_uris') for face in record.get('card_faces', []) if face.get('image_uris')), None)
    if not image_uris:
        return None
    return image_uris.get('thumb') or image_uris.get('small') or image_uris.get('normal')

def _download_one_image(card_id: str, image_uri: str, output_dir: Path, cancel_event: Event, bulk=False) -> str:
    try:
        card_id = str(UUID(card_id))
        if has_cached_image(output_dir, card_id):
            return 'skipped'
        parsed_uri = urlparse(image_uri)
        if parsed_uri.scheme != 'https' or parsed_uri.hostname not in {'cards.scryfall.io', 'c1.scryfall.com'} or parsed_uri.username or parsed_uri.password:
            return 'failed'
        if cancel_event.is_set():
            return 'cancelled'
        data = bytearray()
        method = pooled_get if bulk else requests.get
        with tracked_request(method, image_uri, headers=SCRYFALL_HEADERS, timeout=(5, 30), stream=True, bulk=bulk, cancel=cancel_event) as response:
            response.raise_for_status()
            for chunk in response.iter_content(65536):
                if cancel_event.is_set():
                    return 'cancelled'
                data.extend(chunk)
                if len(data) > MAX_IMAGE_BYTES:
                    return 'failed'
        if cancel_event.is_set():
            return 'cancelled'
        store_cached_image(output_dir, card_id, 'small', bytes(data))
        return 'downloaded'
    except NetworkUnavailable:
        return 'offline'
    except ServiceRestricted:
        return 'restricted'
    except RequestCancelled:
        return 'cancelled'
    except requests.HTTPError as error:
        return 'retry' if error.response is not None and error.response.status_code >= 500 else 'failed'
    except (OSError, ValueError, TypeError, requests.RequestException):
        return 'failed'

def download_all_images(output_dir: Path, progress_callback, cancel_event: Event, total_hint: int=0, languages: set[str] | None=None) -> dict:
    with activity('Downloading catalog images', total_hint, 'cards', priority=10) as progress:

        def report(done, total, downloaded, skipped, failed):
            progress.update(
                done, total,
                tr('{downloaded} new · {skipped} cached · {failed} errors').format(
                    downloaded=f'{downloaded:,}', skipped=f'{skipped:,}', failed=f'{failed:,}'
                ),
            )
            progress_callback(done, total, downloaded, skipped, failed)
        return _download_all_images(output_dir, report, cancel_event, total_hint, languages)

def _download_bulk_image(card_id, uri, folder, stop):
    for attempt in range(3):
        result = _download_one_image(card_id, uri, folder, stop, bulk=True)
        if result != 'retry':
            return result
        if stop.wait(0.5 * 2 ** attempt):
            return 'cancelled'
    return 'failed'

def _download_all_images(output_dir, progress_callback, cancel_event, total_hint, languages=None):
    output_dir.mkdir(parents=True, exist_ok=True)
    metadata = get_bulk_metadata()
    download_uri = metadata.get('jsonl_download_uri')
    if not _is_trusted_download_uri(download_uri):
        raise ValueError('Scryfall returned an unexpected bulk URL')
    done = downloaded = skipped = failed = 0
    stopped = ''
    stop = Event()
    pending = set()
    selected_languages = {str(language).strip().lower() for language in languages} if languages is not None else None

    def collect(futures):
        nonlocal done, downloaded, skipped, failed, stopped
        for future in futures:
            try:
                result = future.result()
            except Exception:
                logger.exception('Unexpected card image worker failure')
                result = 'failed'
            if result in ('offline', 'restricted'):
                stopped = result
                stop.set()
                continue
            if result == 'cancelled':
                continue
            done += 1
            if result == 'downloaded':
                downloaded += 1
            elif result == 'skipped':
                skipped += 1
            else:
                failed += 1
            progress_callback(done, max(total_hint, done), downloaded, skipped, failed)
    try:
        with tracked_request(requests.get, download_uri, headers=SCRYFALL_HEADERS, timeout=(5, 120), stream=True) as bulk_response:
            bulk_response.raise_for_status()
            with gzip.GzipFile(fileobj=bulk_response.raw) as compressed:
                with io.TextIOWrapper(compressed, encoding='utf-8') as lines:
                    with ThreadPoolExecutor(max_workers=16, thread_name_prefix='card-download') as pool:
                        try:
                            for line in lines:
                                if cancel_event.is_set() or stop.is_set():
                                    break
                                if not line.strip():
                                    continue
                                record = json.loads(line)
                                if selected_languages is not None and str(record.get('lang') or '').lower() not in selected_languages:
                                    continue
                                card_id = record.get('id')
                                uri = _small_image_uri(record)
                                if not card_id or not uri:
                                    done += 1
                                    skipped += 1
                                    progress_callback(done, max(total_hint, done), downloaded, skipped, failed)
                                    continue
                                pending.add(pool.submit(_download_bulk_image, card_id, uri, output_dir, stop))
                                while len(pending) >= 32 and (not stop.is_set()) and (not cancel_event.is_set()):
                                    ready, pending = wait(pending, timeout=0.2, return_when=FIRST_COMPLETED)
                                    collect(ready)
                            while pending and (not stop.is_set()) and (not cancel_event.is_set()):
                                ready, pending = wait(pending, timeout=0.2, return_when=FIRST_COMPLETED)
                                collect(ready)
                        finally:
                            stop.set()
                            for future in pending:
                                future.cancel()
    finally:
        stop.set()
    return {'total': done, 'downloaded': downloaded, 'skipped': skipped, 'failed': failed, 'cancelled': cancel_event.is_set(), 'offline': stopped == 'offline', 'restricted': stopped == 'restricted'}

@overload
def write_cards_csv(cards: Iterable[Card], date: str, output_dir: Path | None=None, *, return_count: Literal[True]) -> tuple[Path, int]:
    ...

@overload
def write_cards_csv(cards: Iterable[Card], date: str, output_dir: Path | None=None, *, return_count: Literal[False]=...) -> Path:
    ...

def write_cards_csv(cards: Iterable[Card], date: str, output_dir: Path | None=None, *, return_count: bool=False) -> Path | tuple[Path, int]:
    if output_dir is None:
        output_dir = Path(__file__).resolve().parent / 'price_data'
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f'mtg_card_data_all_{date}.csv'
    iterator = iter(cards)
    first = next(iterator, None)
    if first is None:
        raise RuntimeError('Scryfall returned an empty catalog')
    count = 1
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', newline='', encoding='utf-8', dir=output_dir, suffix='.tmp', delete=False) as output_file:
            temporary = Path(output_file.name)
            writer = csv.writer(output_file)
            writer.writerow(first.get_csv_header().rstrip('\n').split(','))
            writer.writerow(first.to_csv_row())
            for card in iterator:
                writer.writerow(card.to_csv_row())
                count += 1
        os.replace(temporary, output_path)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
    return (output_path, count) if return_count else output_path
if __name__ == '__main__':
    import sys
    from update_installer import handle_installer_command
    installer_result = handle_installer_command(sys.argv)
    if installer_result is not None:
        raise SystemExit(installer_result)
    from tracker_gui import main as launch_tracker
    sys_exit = launch_tracker()
    raise SystemExit(sys_exit)
