# MTG Collection Tracker

A free desktop app for tracking a physical Magic: The Gathering collection, building decks, and identifying cards with a webcam. Your collection stays on your computer. Card data and images come from [Scryfall](https://scryfall.com/).

## Download

Choose the installer for your operating system:

- **Windows 10/11 (64-bit):** [Download the Windows installer](https://github.com/ZeusLeon2002/MTG-collection-tracker/releases/latest/download/MTG-Collection-Tracker-Setup.exe)
- **Debian or Ubuntu Linux (64-bit):** [Download the Linux package](https://github.com/ZeusLeon2002/MTG-collection-tracker/releases/latest/download/mtg-collection-tracker_amd64.deb)

The download links become active after the first public release. All releases and checksums are on the [GitHub Releases page](https://github.com/ZeusLeon2002/MTG-collection-tracker/releases). Install the downloaded file: run the Windows setup program, or open the `.deb` with your Linux package installer. The first launch asks which languages' card images to download and prepares the selected data with a progress indicator.

The installers do not bundle Scryfall's full catalog or card images. The app downloads the catalog when needed and gets images on demand or in a bulk download you choose. This keeps the installer much smaller than a full local image library.

## Features

### Collection and card catalog

- Search individual printings, languages, sets, collector numbers, colors, finishes, and rarities.
- Browse results as a list or image grid; view double-faced cards and open large images full screen.
- Track exact physical printings, quantities, normal or foil finish, and estimated USD value.
- Import text and MTG Arena lists, or paste a list directly. Export plain text, MTG Arena text, or the app's lossless JSON exchange format.
- Store preferences such as language, filters, column widths, and view settings between launches.

### Deck builder

- Build and organize decks in list or grid view, with a commander cover when applicable.
- Supports Standard, Modern, Pioneer, Legacy, Vintage, Pauper, Historic, Commander, Standard Brawl, Historic Brawl, Draft, and Sealed.
- Checks deck size, copy limits, format legality, commander eligibility and pairs, and color identity when rules data is available.
- Reserves physical copies so the same copy cannot be assigned to multiple decks. Missing cards can be represented as gray proxies and reconciled when copies are added to the collection.
- Import deck text or the app's deck JSON format; export text or JSON. Replace a deck card with another compatible printing from your collection.

### Webcam scanner

- Captures and analyzes the card continuously. It uses OCR for the name and a local visual index of cached card images to help find matches.
- Keeps the best match visible, lists alternatives, and queues cards so you can review quantities and finishes before adding them.
- Lets you choose which languages to include in the local image catalog. More cached images can help visual matching, especially when OCR is unclear, at the cost of disk space and an initial indexing pass.
- Scanner recognition is best with a steady, well-lit, glare-free card. It can still miss cards when text is obscured or the camera image is blurred.

### Updates and data

- Checks GitHub Releases for newer versions and verifies installer size and SHA-256 before offering an update.
- Updating the app does not remove the collection database, saved preferences, downloaded catalog, or image cache.
- Theme, language, and download activity controls are available in the app.

## Data and privacy

The database, preferences, downloaded catalog, and image cache are stored locally. The app does not require an account and does not upload your collection. It connects to Scryfall for card catalog, rules, pricing, and images, and to GitHub for release checks and installers.

When run from source, local data is kept in the project folder. Installed builds use:

- Windows: `%LOCALAPPDATA%\MTG Collection Tracker`
- Linux: `$XDG_DATA_HOME/MTG Collection Tracker`, or `~/.local/share/MTG Collection Tracker` when `XDG_DATA_HOME` is unset

Back up this folder before moving to an older app version. A newer version may add database fields that older versions do not understand.

## Run from source

Python 3.10 or newer is required. Open a terminal in the project folder:

### Linux

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py
```

On Linux, Qt may need system libraries for X11 or Wayland. If the app reports that the Qt platform plugin cannot start, install the platform dependencies for your distribution, including `libxcb-cursor0` on Ubuntu-based systems.

### Windows PowerShell

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

The scanner uses OpenCV. OCR uses Tesseract; the Windows installer bundles Tesseract and English OCR data. Linux packages recommend installing Tesseract and its English language data.

## Build installers

Build each installer on its target operating system. PyInstaller does not cross-compile Windows and Linux executables.

### Linux

On Ubuntu 22.04 or a compatible x86-64 Linux system:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-build.txt
./build_linux.sh
./packaging/linux/build_deb.sh
```

The Debian package is written to `release/linux/mtg-collection-tracker_amd64.deb`.

### Windows

Install Inno Setup 6, then in PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\build_windows.ps1
.\packaging\windows\prepare_tesseract.ps1
$version = (& .\.venv\Scripts\python.exe -c "from app_version import VERSION; print(VERSION)").Trim()
& "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" "/DAppVersion=$version" packaging\windows\installer.iss
```

The installer is written to `release/windows/MTG-Collection-Tracker-Setup.exe`.

## Publish a release

The `Build and publish installers` GitHub Actions workflow runs the test suite and builds both installers. Run it manually from the Actions tab:

1. Leave **publish** unchecked to build and retain temporary installers only.
2. Check **publish** to create a public GitHub Release with the Windows and Debian installers.

The release job uses the repository's temporary `GITHUB_TOKEN`; no personal access token or separate release server is needed. Make sure this repository is public and that Actions can create releases. Increment `VERSION` in `app_version.py` and update `packaging/release_notes.md` before each release. Existing release tags are never overwritten.

## License and attribution

This repository does not currently include a license for the application source. Publishing the repository makes it viewable, but does not grant permission to reuse or redistribute the source code. The installers include third-party components; see `packaging/third_party/NOTICE.txt`. Magic: The Gathering is a trademark of Wizards of the Coast. This project is an independent fan-made tool and is not affiliated with Wizards of the Coast.
