# Building and publishing releases

This repository is both the public source repository and the release host. The app checks the latest stable GitHub Release in the repository configured in `src/app_version.py`. GitHub Releases stores the Windows and Debian installers; no separate server or personal access token is required.

## Before the first public release

1. Set this repository to **Public** in GitHub repository settings.
2. In **Settings → Actions → General → Workflow permissions**, allow the workflow token to write repository contents, or confirm that the publish job's `contents: write` permission is allowed by the organization.
3. Push the source, packaging files, and workflow to the default branch.
4. In **Actions → Build and publish installers → Run workflow**, leave **publish** unchecked for a build-only run. Check it to publish a release.
5. Download both installer artifacts from the resulting release and install them on clean Windows and Debian/Ubuntu machines before sharing the release.

The workflow runs the unit suite, builds on Ubuntu 22.04 and Windows x64, and uploads temporary build artifacts. When publication is selected, it creates a `vVERSION` release in this repository and uploads:

- `MTG-Collection-Tracker-Setup.exe`
- `mtg-collection-tracker_amd64.deb`

GitHub calculates a SHA-256 digest for each release asset. The app checks the asset name, size, version and digest before staging the installer. Do not publish an installer without a GitHub-provided asset digest.

## Publishing updates

1. Increment `VERSION` in `src/app_version.py` using `major.minor.patch`.
2. Update `packaging/release_notes.md`.
3. Push the changes to the default branch.
4. Run the workflow with **publish** checked.

The workflow refuses to overwrite an existing version tag and refuses publication if the repository is private. The app checks for updates at startup when installed and also offers **Settings → Check for app updates**.

## User installation

- **Windows 10/11 x64:** run `MTG-Collection-Tracker-Setup.exe`. It installs for the current user, creates a Start menu shortcut, and bundles Tesseract with English OCR data.
- **Debian/Ubuntu x64:** open `mtg-collection-tracker_amd64.deb` with the system package installer. The package requires glibc 2.35 or later and recommends Tesseract OCR, English OCR data, and PolicyKit. The app can use PolicyKit to install a downloaded update.
- **Other Linux distributions:** the portable one-file build can be created with `scripts/build_linux.sh`, but automatic package installation is only enabled for Debian-based systems.

The collection database, saved preferences, downloaded catalog and image cache are kept in the user's data directory, outside the installation directory. Normal app updates do not replace these files. SQLite migrations retain existing data and create a backup before the legacy schema migration. Ask users to back up their data before testing an older app build; an old build may not understand fields introduced by a newer version.

## Build locally

Build on the target operating system. PyInstaller does not cross-compile Windows and Linux executables.

### Linux

Use Ubuntu 22.04 or a compatible x86-64 system:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-build.txt
./scripts/build_linux.sh
./packaging/linux/build_deb.sh
```

The Debian package is written to `release/linux/mtg-collection-tracker_amd64.deb`.

### Windows

Install Inno Setup 6. Then run in PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\scripts\build_windows.ps1
.\packaging\windows\prepare_tesseract.ps1
$version = (& .\.venv\Scripts\python.exe -c "import sys; sys.path.insert(0, 'src'); from app_version import VERSION; print(VERSION)").Trim()
& "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" "/DAppVersion=$version" packaging\windows\installer.iss
```

The installer is written to `release/windows/MTG-Collection-Tracker-Setup.exe`.

## Signing and licensing

Installers are not signed with a project-owned Windows Authenticode certificate. Windows may show an unknown-publisher warning. The SHA-256 digest detects a changed or incomplete release file; it does not independently identify the publisher.

The app source has no project license yet. The public repository is viewable, but reuse and redistribution rights have not been granted. Third-party notices for bundled components are in `packaging/third_party/NOTICE.txt`.

