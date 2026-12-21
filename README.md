# MTG Collection Tracker

Manage a personal Magic: The Gathering collection using card data from [Scryfall](https://scryfall.com/).
The tracker records quantities and finishes, estimates value from catalog prices, and exports plain text or MTG Arena deck lists.

## Completed Functions
- Scryfall calls and cataloguing of all MTG cards in csv format
- Local card inventory with quantity and finish tracking
- Plain text and MTG Arena list exports

## Collection Tracker
Run `python main.py` from the project folder. The tracker uses the latest
`price_data/mtg_card_data_*.csv` catalog and saves your inventory in the ignored
`collection_tracker.sqlite3` database. It checks Scryfall's small metadata endpoint at startup
and downloads the bulk only when a newer catalog exists. Use **Actualizar catálogo** to force
a manual refresh. If there is no catalog, the app asks before downloading it. It also asks before
the first image download. A sample of 20 Scryfall small images averaged about 14 KB each; for
the current 120,314-print catalog, downloading every image is estimated at about 1.7 GB (1.6 GiB).
The actual size varies, and some cards have no image. Choose a full download or **Solo al verlas**,
which caches only cards you select. Full downloads run in the background, can be cancelled and
resumed, and are stored under the ignored `images/cache/` folder. **Configuración** lets you choose
whether to ask, download everything automatically, or use on-demand images. Selecting a search
result loads its image in the preview panel; cached images are reused.

## Windows Executable
Install the build dependencies with `.venv\Scripts\python.exe -m pip install -r requirements-build.txt`,
then run `powershell -ExecutionPolicy Bypass -File .\build_windows.ps1`. The bypass applies only
to that PowerShell process. The one-file executable is written to
`dist/MTG Collection Tracker.exe` with the app icon and Python libraries included. Existing
database, catalog, and image-cache files are not bundled. On first launch, the app creates a fresh
database and stores catalog data and image cache under `%LOCALAPPDATA%\MTG Collection Tracker`;
catalog and card images are downloaded only when the app needs them. Development-mode data in the
project folder is left untouched and is not migrated into the executable's clean data directory.

MTG Arena export uses its deck-list format (`Deck` followed by card lines). Arena does not
preserve foil finishes, so foil and nonfoil copies of the same printing are combined.

## Planned Features
- Deck building
  - Sort by format
