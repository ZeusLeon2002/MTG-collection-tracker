#!/usr/bin/env bash
set -euo pipefail
project_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
python_executable="${PYTHON:-$project_dir/.venv/bin/python}"
if [[ ! -x "$python_executable" ]]; then
    echo "Create .venv and install requirements-build.txt, or set PYTHON to a Python executable." >&2
    exit 1
fi
cd "$project_dir"
"$python_executable" -m PyInstaller --noconfirm --clean --onefile --windowed \
    --name "MTG Collection Tracker" --add-data "$project_dir/assets:assets" src/main.py
