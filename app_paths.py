import os
import sys
from pathlib import Path
PROJECT_DIR = Path(__file__).resolve().parent
RESOURCE_DIR = Path(getattr(sys, '_MEIPASS', PROJECT_DIR))
if getattr(sys, 'frozen', False):
    if sys.platform == 'win32':
        APP_DATA_DIR = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'MTG Collection Tracker'
    else:
        APP_DATA_DIR = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local' / 'share') / 'MTG Collection Tracker'
else:
    APP_DATA_DIR = PROJECT_DIR
CATALOG_DIR = APP_DATA_DIR / 'price_data'
DATABASE_PATH = APP_DATA_DIR / 'collection_tracker.sqlite3'
IMAGE_CACHE_DIR = APP_DATA_DIR / 'images' / 'cache'
ICON_PATH = RESOURCE_DIR / 'assets' / 'app_icon.png'
