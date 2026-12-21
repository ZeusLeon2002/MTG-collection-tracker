#  Copyright (c) Matthew Buglass
#  Author: Matthew Buglass
#  Maintainer: Matthew Buglass
#  Website: matthewbuglass.com
#  Date: 9/22/21, 5:41 PM
import gzip
import csv
import io
import json
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime, timezone
from pathlib import Path
from threading import Event
from urllib.parse import urlparse

import requests
from PIL import Image, UnidentifiedImageError

from card import Card

SCRYFALL_HEADERS = {"User-Agent": "MTG-collection-tracker/1.0"}
METADATA_URL = "https://api.scryfall.com/bulk-data/default-cards"
MAX_IMAGE_BYTES = 5_000_000
IMAGE_REQUEST_INTERVAL = 0.1
_image_request_state = threading.local()


def get_bulk_metadata():
    with requests.get(METADATA_URL, headers=SCRYFALL_HEADERS, timeout=(5, 30)) as response:
        response.raise_for_status()
        return response.json()


def _updated_at(metadata: dict) -> datetime:
    return datetime.fromisoformat(metadata["updated_at"].replace("Z", "+00:00")).astimezone(timezone.utc)


def _catalog_timestamp(path: Path):
    prefix = "mtg_card_data_"
    if not path.stem.startswith(prefix):
        return None
    try:
        return datetime.strptime(path.stem[len(prefix):], "%Y-%m-%d_%H-%M-%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _is_trusted_download_uri(uri: str) -> bool:
    try:
        parsed_uri = urlparse(uri)
        port = parsed_uri.port
    except (TypeError, ValueError):
        return False

    return (
        parsed_uri.scheme == "https"
        and parsed_uri.hostname == "data.scryfall.io"
        and port in (None, 443)
        and parsed_uri.username is None
        and parsed_uri.password is None
    )


def get_default_cards(metadata: dict | None = None):
    """
    Queries Scryfall' REST API (https://scryfall.com/docs/api) for current lists of magic cards.

    :return (list, str): A list of current cards in the Scryfall database and the date last updated
    """
    response_json = metadata if metadata is not None else get_bulk_metadata()

    download_uri = response_json["jsonl_download_uri"]
    if not _is_trusted_download_uri(download_uri):
        raise ValueError("Scryfall returned an unexpected bulk-data URL")

    updated_at = _updated_at(response_json)
    date = updated_at.strftime("%Y-%m-%d_%H-%M-%S")

    with requests.get(download_uri, headers=SCRYFALL_HEADERS, timeout=(5, 120), stream=True) as card_response:
        card_response.raise_for_status()
        with gzip.GzipFile(fileobj=card_response.raw) as compressed_data:
            with io.TextIOWrapper(compressed_data, encoding="utf-8") as jsonl_data:
                cards = [Card(json.loads(line)) for line in jsonl_data if line.strip()]
    return cards, date


def update_catalog(force: bool = False, output_dir: Path | None = None) -> tuple[Path, int, bool]:
    if output_dir is None:
        output_dir = Path(__file__).resolve().parent / "price_data"

    metadata = get_bulk_metadata()
    remote_timestamp = _updated_at(metadata).replace(microsecond=0)
    local_catalogs = [
        (path, _catalog_timestamp(path))
        for path in output_dir.glob("mtg_card_data_*.csv")
    ]
    local_catalogs = [(path, timestamp) for path, timestamp in local_catalogs if timestamp is not None]
    if local_catalogs:
        latest_path, latest_timestamp = max(local_catalogs, key=lambda item: item[1])
        if not force and latest_timestamp >= remote_timestamp:
            return latest_path, 0, False

    cards, date = get_default_cards(metadata)
    output_path = write_cards_csv(cards, date, output_dir)
    return output_path, len(cards), True


def _small_image_uri(record: dict) -> str | None:
    image_uris = record.get("image_uris")
    if not image_uris:
        image_uris = next(
            (face.get("image_uris") for face in record.get("card_faces", []) if face.get("image_uris")),
            None,
        )
    if not image_uris:
        return None
    return image_uris.get("small") or image_uris.get("normal")


def _download_one_image(card_id: str, image_uri: str, output_dir: Path, cancel_event: Event) -> str:
    output_path = output_dir / f"{card_id}.jpg"
    if output_path.is_file():
        return "skipped"
    if cancel_event.is_set():
        return "cancelled"

    parsed_uri = urlparse(image_uri)
    if (
        parsed_uri.scheme != "https"
        or parsed_uri.hostname not in {"cards.scryfall.io", "c1.scryfall.com"}
        or parsed_uri.username is not None
        or parsed_uri.password is not None
    ):
        return "failed"

    last_request = getattr(_image_request_state, "last_request", 0.0)
    delay = IMAGE_REQUEST_INTERVAL - (time.monotonic() - last_request)
    if delay > 0 and cancel_event.wait(delay):
        return "cancelled"

    temporary_path = output_dir / f".{card_id}.{threading.get_ident()}.part"
    try:
        with requests.get(
            image_uri,
            headers=SCRYFALL_HEADERS,
            timeout=(5, 30),
            stream=True,
        ) as response:
            _image_request_state.last_request = time.monotonic()
            response.raise_for_status()
            content_length = response.headers.get("Content-Length")
            if content_length and int(content_length) > MAX_IMAGE_BYTES:
                return "failed"

            total_size = 0
            with temporary_path.open("wb") as image_file:
                for chunk in response.iter_content(chunk_size=65536):
                    if cancel_event.is_set():
                        return "cancelled"
                    if not chunk:
                        continue
                    total_size += len(chunk)
                    if total_size > MAX_IMAGE_BYTES:
                        return "failed"
                    image_file.write(chunk)

        with Image.open(temporary_path) as image:
            if image.format != "JPEG":
                return "failed"
            image.verify()
        temporary_path.replace(output_path)
        return "downloaded"
    except (OSError, ValueError, requests.RequestException, UnidentifiedImageError):
        return "failed"
    finally:
        temporary_path.unlink(missing_ok=True)


def download_all_images(
    output_dir: Path,
    progress_callback,
    cancel_event: Event,
    total_hint: int = 0,
    concurrency: int = 8,
) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    metadata = get_bulk_metadata()
    download_uri = metadata.get("jsonl_download_uri")
    if not _is_trusted_download_uri(download_uri):
        raise ValueError("Scryfall devolvió una URL de bulk inesperada")

    done = downloaded = skipped = failed = 0
    pending = set()

    def finish_futures(completed):
        nonlocal done, downloaded, skipped, failed
        for future in completed:
            result = future.result()
            done += 1
            if result == "downloaded":
                downloaded += 1
            elif result == "skipped":
                skipped += 1
            elif result == "failed":
                failed += 1
            progress_callback(done, max(total_hint, done), downloaded, skipped, failed)

    with requests.get(
        download_uri,
        headers=SCRYFALL_HEADERS,
        timeout=(5, 120),
        stream=True,
    ) as bulk_response:
        bulk_response.raise_for_status()
        with gzip.GzipFile(fileobj=bulk_response.raw) as compressed_data:
            with io.TextIOWrapper(compressed_data, encoding="utf-8") as jsonl_data:
                with ThreadPoolExecutor(max_workers=concurrency) as executor:
                    for line in jsonl_data:
                        if cancel_event.is_set():
                            break
                        if not line.strip():
                            continue
                        record = json.loads(line)
                        card_id = record.get("id")
                        image_uri = _small_image_uri(record)
                        if not card_id or not image_uri:
                            done += 1
                            skipped += 1
                            progress_callback(done, max(total_hint, done), downloaded, skipped, failed)
                            continue

                        if (output_dir / f"{card_id}.jpg").is_file():
                            done += 1
                            skipped += 1
                            progress_callback(done, max(total_hint, done), downloaded, skipped, failed)
                            continue

                        pending.add(
                            executor.submit(_download_one_image, card_id, image_uri, output_dir, cancel_event)
                        )
                        if len(pending) >= concurrency * 4:
                            completed, pending = wait(pending, return_when=FIRST_COMPLETED)
                            finish_futures(completed)

                    while pending:
                        completed, pending = wait(pending, return_when=FIRST_COMPLETED)
                        finish_futures(completed)

    return {
        "total": done,
        "downloaded": downloaded,
        "skipped": skipped,
        "failed": failed,
        "cancelled": cancel_event.is_set(),
    }


def write_cards_csv(cards: list[Card], date: str, output_dir: Path | None = None) -> Path:
    if not cards:
        raise RuntimeError("Scryfall returned an empty card list")

    if output_dir is None:
        output_dir = Path(__file__).resolve().parent / "price_data"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"mtg_card_data_{date}.csv"
    with output_path.open("w", newline="", encoding="utf-8") as output_file:
        writer = csv.writer(output_file)
        writer.writerow(cards[0].get_csv_header().rstrip("\n").split(","))
        writer.writerows(card.to_csv_row() for card in cards)
    return output_path


if __name__ == '__main__':
    from tracker_gui import main as launch_tracker

    launch_tracker()

