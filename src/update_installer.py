"""Launch the platform installer after the application closes."""
import os
import sqlite3
import shutil
import subprocess
import sys
import time
from pathlib import Path
from update_service import verify_file
from app_paths import DATABASE_PATH
from i18n import set_language, tr
LINUX_APP = '/opt/mtg-collection-tracker/mtg-collection-tracker'

def fresh_environment():
    env = system_environment() if sys.platform == 'linux' else os.environ.copy()
    env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
    return env

def system_environment():
    env = os.environ.copy()
    original = env.get('LD_LIBRARY_PATH_ORIG')
    if original is None:
        env.pop('LD_LIBRARY_PATH', None)
    else:
        env['LD_LIBRARY_PATH'] = original
    for key in ('QT_PLUGIN_PATH', 'QT_QPA_PLATFORM_PLUGIN_PATH', 'PYTHONPATH', 'PYTHONHOME'):
        env.pop(key, None)
    return env

def can_install_deb():
    return bool(shutil.which('pkexec') and Path('/usr/bin/apt-get').is_file())

def launch_install(path, digest, size):
    path = Path(path).resolve()
    verify_file(path, digest, size)
    if sys.platform == 'win32':
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)
        subprocess.Popen([str(path), '/SILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/CLOSEAPPLICATIONS'], env=fresh_environment())
    elif sys.platform == 'linux' and can_install_deb():
        subprocess.Popen([sys.executable, '--apply-deb', str(path), digest, str(size), str(os.getpid())], env=fresh_environment(), start_new_session=True)
    else:
        raise RuntimeError('No compatible installer was found.')

def _show_error(message):
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication([])
    QMessageBox.warning(None, tr('Could not install update'), tr(message))
    return app

def _load_saved_language():
    try:
        uri = DATABASE_PATH.resolve().as_uri() + '?mode=ro'
        with sqlite3.connect(uri, uri=True, timeout=2) as db:
            row = db.execute("SELECT value FROM app_meta WHERE key='language'").fetchone()
        if row:
            set_language(row[0])
    except (OSError, sqlite3.Error, ValueError):
        pass

def apply_deb(path, digest, size, parent_pid):
    """Runs in a fresh application process, with privilege escalation handled by polkit."""
    _load_saved_language()
    try:
        if sys.platform != 'linux' or not can_install_deb():
            raise RuntimeError('apt and a polkit authorization agent are required.')
        path = Path(path).resolve()
        verify_file(path, digest, size)
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            try:
                os.kill(parent_pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.2)
        else:
            raise RuntimeError('The previous app is still open. Try again.')
        pkexec = shutil.which('pkexec')
        if pkexec is None:
            raise RuntimeError('pkexec was not found.')
        from PySide6.QtWidgets import QApplication, QProgressDialog
        app = QApplication.instance() or QApplication([])
        progress = QProgressDialog(tr('Authorizing and installing update…'), '', 0, 0)
        progress.setWindowTitle(tr('MTG Card Collection Tracker'))
        progress.setCancelButton(None)
        progress.setMinimumDuration(0)
        progress.show()
        app.processEvents()
        process = subprocess.Popen([pkexec, '/usr/bin/apt-get', 'install', '-y', str(path)], env=system_environment())
        while process.poll() is None:
            app.processEvents()
            time.sleep(0.1)
        progress.close()
        if process.returncode:
            raise RuntimeError('Installation was canceled or the package manager reported an error.')
        if Path(LINUX_APP).is_file():
            subprocess.Popen([LINUX_APP], env=fresh_environment(), start_new_session=True)
        return 0
    except Exception as error:
        _show_error(str(error))
        return 1

def handle_installer_command(args):
    if len(args) == 6 and args[1] == '--apply-deb':
        try:
            return apply_deb(args[2], args[3], int(args[4]), int(args[5]))
        except ValueError:
            return 1
    return None
