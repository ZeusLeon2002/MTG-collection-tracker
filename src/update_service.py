"""Check public GitHub releases and stage verified platform installers."""
import hashlib
import os
import platform
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from threading import Event
import requests
from app_version import RELEASE_REPOSITORY, VERSION
from download_progress import activity
_TAG = re.compile('v(\\d+)\\.(\\d+)\\.(\\d+)')
_DIGEST = re.compile('sha256:([a-fA-F0-9]{64})')
_ASSETS = {'win32': 'MTG-Collection-Tracker-Setup.exe', 'linux': 'mtg-collection-tracker_amd64.deb'}
_MAX_SIZE = 2 * 1024 ** 3

class UpdateError(Exception):
    pass

@dataclass(frozen=True)
class Release:
    version: str
    tag: str
    notes: str
    page: str
    asset: str = ''
    digest: str = ''
    size: int = 0

def version_tuple(value):
    match = _TAG.fullmatch('v' + value)
    if not match:
        raise UpdateError('Invalid version format.')
    return tuple(map(int, match.groups()))

def platform_asset():
    if platform.machine().lower() not in ('amd64', 'x86_64'):
        return ''
    if sys.platform == 'linux' and (not Path('/etc/debian_version').is_file()):
        return ''
    return _ASSETS.get(sys.platform, '')

def parse_release(data, current=VERSION, asset_name=None):
    tag = data.get('tag_name', '')
    match = _TAG.fullmatch(tag)
    if not match or data.get('draft') or data.get('prerelease'):
        return None
    version = tag[1:]
    if version_tuple(version) <= version_tuple(current):
        return None
    asset_name = platform_asset() if asset_name is None else asset_name
    page = f'https://github.com/{RELEASE_REPOSITORY}/releases/tag/{tag}'
    for asset in data.get('assets', []):
        if not asset_name or asset.get('name') != asset_name:
            continue
        digest = _DIGEST.fullmatch(asset.get('digest') or '')
        size = asset.get('size', 0)
        if digest and isinstance(size, int) and (0 < size < _MAX_SIZE):
            return Release(version, tag, str(data.get('body') or ''), page, asset_name, digest.group(1).lower(), size)
    return Release(version, tag, str(data.get('body') or ''), page)

def check_for_update():
    url = f'https://api.github.com/repos/{RELEASE_REPOSITORY}/releases/latest'
    headers = {'User-Agent': f'MTG-Collection-Tracker/{VERSION}', 'Accept': 'application/vnd.github+json'}
    with requests.get(url, headers=headers, timeout=(5, 15)) as response:
        if response.status_code == 404:
            raise UpdateError('No public releases are available yet.')
        if response.status_code in (403, 429):
            raise UpdateError('GitHub has rate limited requests. Try again later.')
        response.raise_for_status()
        return parse_release(response.json())

def verify_file(path, digest, size):
    if not re.fullmatch('[a-f0-9]{64}', digest) or not 0 < size < _MAX_SIZE:
        raise UpdateError('Verification information is invalid.')
    if path.stat().st_size != size:
        raise UpdateError('Installer size does not match.')
    sha = hashlib.sha256()
    with path.open('rb') as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b''):
            sha.update(chunk)
    if sha.hexdigest() != digest:
        raise UpdateError('Installer failed SHA-256 verification.')

def download_update(release, folder: Path, cancel: Event):
    if cancel.is_set():
        return None
    if not _TAG.fullmatch(release.tag) or release.asset not in _ASSETS.values() or (not re.fullmatch('[a-f0-9]{64}', release.digest)) or (not 0 < release.size < _MAX_SIZE):
        raise UpdateError('No verified installer is available for this system.')
    folder = folder / release.tag
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / release.asset
    if target.exists():
        try:
            verify_file(target, release.digest, release.size)
            return target
        except UpdateError:
            pass
    url = f'https://github.com/{RELEASE_REPOSITORY}/releases/download/{release.tag}/{release.asset}'
    temporary = None
    try:
        with activity('Downloading update', release.size, priority=20) as progress:
            with requests.get(url, headers={'User-Agent': f'MTG-Collection-Tracker/{VERSION}'}, stream=True, timeout=(8, 45)) as response:
                response.raise_for_status()
                with tempfile.NamedTemporaryFile(dir=folder, suffix='.part', delete=False) as file:
                    temporary = Path(file.name)
                    done = 0
                    for chunk in response.iter_content(256 * 1024):
                        if cancel.is_set():
                            return None
                        if not chunk:
                            continue
                        done += len(chunk)
                        if done > release.size:
                            raise UpdateError('Download exceeds the expected size.')
                        file.write(chunk)
                        progress.update(done)
        verify_file(temporary, release.digest, release.size)
        os.replace(temporary, target)
        return target
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
