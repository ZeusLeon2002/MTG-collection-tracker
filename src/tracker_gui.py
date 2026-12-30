"""Desktop interface for the collection tracker (Qt for Python)."""
import sys
import threading
import time
import json
from datetime import datetime, timezone
from pathlib import Path
from PySide6.QtCore import QAbstractTableModel, QEvent, QModelIndex, QPersistentModelIndex, QObject, QPoint, QRect, QSortFilterProxyModel, QSize, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices, QIcon, QPixmap
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QDialogButtonBox, QCheckBox, QFormLayout, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QGraphicsBlurEffect, QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton, QSpinBox, QSplitter, QStackedWidget, QTabWidget, QTableView, QToolButton, QInputDialog, QScrollArea, QStyle, QStyleOptionTabWidgetFrame, QVBoxLayout, QWidget
from app_paths import APP_DATA_DIR, CATALOG_DIR, DATABASE_PATH, ICON_PATH, IMAGE_CACHE_DIR
from app_extras import CollectionProgressDialog, CopyDetailsDialog, ExtrasStore, TableToolsDialog, WishlistDialog
from app_version import VERSION
from appearance import COLOR_ROLE, ColorDelegate, apply_theme, mono_icon
from card_viewer import CardViewer, PreviewLabel
from card_browser import CardBrowser, ImageGrid, ThumbnailLoader, set_foil_intensity
from card_languages import language_name
from card_languages import LANGUAGE_NAMES
from card_filters import CardFilters, matches_card
from collection_exchange import export_collection_text, import_collection_text
from collection_store import CollectionStore, import_collection
from exchange_dialogs import ExportPreviewDialog, ImportSourceDialog, InventoryPrintingDialog
from deck_service import DeckStore
from deck_ui import DeckPanel
from download_widget import DownloadIndicator
from image_estimate import estimate_images
from image_service import load_preview
from image_cache import compact_cache
from i18n import get_language, set_language, set_widget_text, show_information, show_question, show_warning, translate_tree, tr
from main import catalog_files, _catalog_timestamp, download_all_images, get_bulk_metadata, update_catalog
from network_status import network_failed
from setup_wizard import FirstRunWizard
from startup_splash import StartupSplash
from ui_state import decode_state, encode_state
from update_installer import can_install_deb, launch_install
from update_service import check_for_update, download_update
from visual_index import build_index, indexable_count
ROW_ROLE = int(Qt.ItemDataRole.UserRole) + 1
SORT_ROLE = ROW_ROLE + 1
CATALOG_COLUMNS = (('display_name', 'Card'), ('set_code', 'Set'), ('collector_number', 'No.'), ('lang', 'Language'), ('rarity', 'Rarity'), ('color_identity', 'Color'), ('price_usd', 'Regular USD'), ('price_foil_usd', 'Foil USD'), ('deck_usage', 'In decks'))
INVENTORY_COLUMNS = (('display_name', 'Card'), ('set_code', 'Set'), ('collector_number', 'No.'), ('lang', 'Language'), ('color_identity', 'Color'), ('rarity', 'Rarity'), ('finish', 'Finish'), ('quantity', 'Copies'), ('date_added', 'Date added'), ('location', 'Location'), ('condition', 'Condition'), ('unit_price', 'Unit price'), ('total', 'Subtotal'), ('deck_usage', 'In decks'))

class CardTableModel(QAbstractTableModel):

    def __init__(self, columns, parent=None):
        super().__init__(parent)
        self.columns = columns
        self.rows = []

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent: QModelIndex | QPersistentModelIndex=QModelIndex()):
        return 0 if parent.isValid() else len(self.columns)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return tr(self.columns[section][1])
        return None

    def retranslate(self):
        if self.columns:
            self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, len(self.columns) - 1)
        if self.rows and self.columns:
            self.dataChanged.emit(
                self.index(0, 0), self.index(len(self.rows) - 1, len(self.columns) - 1),
                [Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole],
            )

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        if role == ROW_ROLE:
            return row
        key = self.columns[index.column()][0]
        value = row.get(key)
        if key == 'display_name' and (not value):
            value = row.get('name')
        if role == COLOR_ROLE:
            return row.get('color_identity') or ''
        if role == Qt.ItemDataRole.ToolTipRole and key == 'color_identity':
            return ', '.join((tr(ColorDelegate.NAMES[c]) for c in 'WUBRG' if c in (value or ''))) or tr('Colorless')
        if role == Qt.ItemDataRole.ToolTipRole and key == 'display_name':
            return str(value or '')
        if role == SORT_ROLE:
            if value is None:
                return -1 if key in {'price_usd', 'price_foil_usd', 'unit_price', 'total'} else ''
            return value.casefold() if isinstance(value, str) else value
        if role == Qt.ItemDataRole.DisplayRole:
            if key == 'deck_usage':
                return tr(str(value or ''))
            if key == 'condition':
                return tr(str(value or '')) if value else '—'
            if key == 'date_added':
                return value or '—'
            if key == 'rarity':
                return tr(str(value or ''))
            if key in {'price_usd', 'price_foil_usd', 'unit_price', 'total'}:
                return f'${value:,.2f}' if value is not None else '—'
            if key == 'color_identity':
                return ''
            return '' if value is None else str(value)
        return None

    def replace(self, rows):
        self.beginResetModel()
        self.rows = [dict(row) for row in rows]
        self.endResetModel()

    def append(self, rows):
        rows = [dict(row) for row in rows]
        if not rows:
            return
        start = len(self.rows)
        self.beginInsertRows(QModelIndex(), start, start + len(rows) - 1)
        self.rows.extend(rows)
        self.endInsertRows()

class CardFilterProxy(QSortFilterProxyModel):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.criteria = None

    def set_criteria(self, criteria):
        self.criteria = criteria
        self.invalidate()

    def filterAcceptsRow(self, source_row, source_parent):
        if not self.criteria or self.sourceModel() is None:
            return True
        row = self.sourceModel().index(source_row, 0, source_parent).data(ROW_ROLE)
        return bool(row and matches_card(row, self.criteria))

class Events(QObject):
    finished = Signal(str, object, object)
    preview = Signal(int, object, object)
    progress = Signal(object)
    indexing = Signal(bool)


class CatalogSyncOverlay(QWidget):
    """Modal visual feedback while the local SQLite catalog is synchronized."""

    def __init__(self, parent, language):
        super().__init__(parent)
        self.setObjectName('catalogSyncOverlay')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        root = QVBoxLayout(self)
        root.addStretch(1)
        self.card = QFrame(self)
        self.card.setObjectName('catalogSyncCard')
        self.card.setMinimumWidth(420)
        self.card.setMaximumWidth(520)
        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(30, 28, 30, 28)
        card_layout.setSpacing(14)
        self.title = QLabel('Synchronizing card catalog')
        self.title.setObjectName('catalogSyncTitle')
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail = QLabel('Updating the local card database. The interface will be available again when this finishes.')
        self.detail.setObjectName('catalogSyncDetail')
        self.detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail.setWordWrap(True)
        self.detail.setMinimumHeight(52)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(9)
        card_layout.addWidget(self.title)
        card_layout.addWidget(self.detail)
        card_layout.addSpacing(5)
        card_layout.addWidget(self.progress)
        root.addWidget(self.card, 0, Qt.AlignmentFlag.AlignHCenter)
        root.addStretch(1)
        self.setStyleSheet('''
            QWidget#catalogSyncOverlay { background: rgba(7, 8, 10, 165); }
            QFrame#catalogSyncCard { background: #1c1d1f; border: 1px solid #9a7a3d; border-radius: 18px; }
            QLabel#catalogSyncTitle { color: #f2efe8; font-size: 17px; font-weight: 650; background: transparent; border: 0; }
            QLabel#catalogSyncDetail { color: #c5c1b9; font-size: 13px; background: transparent; border: 0; }
            QProgressBar { background: #36383b; border: 0; border-radius: 4px; }
            QProgressBar::chunk { background: #c6a45f; border-radius: 4px; }
        ''')
        translate_tree(self, language)

    def mousePressEvent(self, event):
        event.accept()

    def mouseReleaseEvent(self, event):
        event.accept()

    def keyPressEvent(self, event):
        event.accept()


class CopyListView(QWidget):
    """Copy-by-copy inventory page embedded in the collection tab."""
    back_requested = Signal()

    def __init__(self, window, parent=None):
        super().__init__(parent)
        self.window = window
        self.initial_key = None
        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        self.back_button = QPushButton('← Collection')
        self.back_button.clicked.connect(self.back_requested.emit)
        header.addWidget(self.back_button)
        self.title = QLabel('Physical copies')
        self.title.setObjectName('viewTitle')
        header.addWidget(self.title, 1)
        self.count_label = QLabel()
        self.count_label.setObjectName('status')
        header.addWidget(self.count_label)
        self.all_button = QPushButton('Show all copies')
        self.all_button.clicked.connect(self.show_all_copies)
        self.all_button.hide()
        header.addWidget(self.all_button)
        layout.addLayout(header)
        self.filters = CardFilters('Filter copies…', self)
        layout.addWidget(self.filters)
        self.table, self.model, self.proxy = window._table(INVENTORY_COLUMNS, filterable=True, parent=self)
        copy_widths = {'display_name': 220, 'set_code': 62, 'collector_number': 72, 'lang': 62,
                       'color_identity': 52, 'rarity': 68, 'finish': 72, 'quantity': 60,
                       'date_added': 94, 'location': 110, 'condition': 100,
                       'unit_price': 84, 'total': 84, 'deck_usage': 130}
        for column, (key, _label) in enumerate(INVENTORY_COLUMNS):
            self.table.setColumnWidth(column, copy_widths.get(key, 85))
        self.browser = CardBrowser(self.table, window.thumb_loader, self)
        self.browser.set_theme(window.theme)
        layout.addWidget(self.browser, 1)
        buttons = QHBoxLayout()
        self.edit_button = QPushButton('Edit selected copy…')
        self.edit_button.clicked.connect(self.edit_selected)
        self.delete_button = QPushButton('Delete selected copy…')
        self.delete_button.clicked.connect(self.delete_selected)
        buttons.addWidget(self.edit_button)
        buttons.addWidget(self.delete_button)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        filter_proxy = self.proxy
        self.filters.changed.connect(lambda: filter_proxy.set_criteria(self.filters.values()))
        filter_proxy.set_criteria(self.filters.values())
        self.filters.set_available_languages(window._available_image_languages())
        self.browser.set_empty_state(
            'No physical copies found', 'Add cards to your collection first.',
            'No copies match these filters', 'Clear a filter or try a different search.',
        )
        self.table.doubleClicked.connect(lambda _index: self.edit_selected())
        self.table.selectionModel().currentRowChanged.connect(self._physical_copy_selected)
        self.browser.grid.activated.connect(lambda _row: self.edit_selected())
        self.browser.grid.context_row.connect(self._grid_context_menu)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.refresh()

    def _physical_copy_selected(self, current, _previous):
        row = self.window._row(current)
        if row:
            self.window._queue_preview(row)

    def set_scope(self, row=None):
        self.initial_key = (row['card_id'], row['finish']) if isinstance(row, dict) else None
        self.filters.clear()
        self.all_button.setVisible(self.initial_key is not None)
        if isinstance(row, dict):
            name = row.get('display_name') or row.get('name') or tr('Physical copies')
            set_code = row.get('set_code', '')
            collector = row.get('collector_number', '')
            self.title.setText(f'{name} · {set_code} #{collector} · {tr(row.get("finish", "Normal"))}')
            self.filters.query.setText(name)
            self.filters.finish.setCurrentIndex(max(0, self.filters.finish.findData(row.get('finish', ''))))
        else:
            set_widget_text(self.title, 'Physical copies')
        self.refresh()

    def show_all_copies(self):
        self.set_scope()

    def refresh(self):
        selected_id = None
        current = self.table.currentIndex()
        if current.isValid():
            row = current.data(ROW_ROLE)
            selected_id = row.get('copy_id') if row else None
        rows = []
        sources = self.window.store.copies(*self.initial_key) if self.initial_key else self.window.store.copies()
        if self.initial_key:
            card = self.window.store.get_card(self.initial_key[0])
            if card:
                label = card['display_name'] or card['name']
                set_widget_text(self.title, f'{label} · {card["set_code"]} #{card["collector_number"]} · {tr(self.initial_key[1])}')
        else:
            set_widget_text(self.title, 'Physical copies')
        for source in sources:
            row = dict(source)
            row['in_deck'] = bool(row.get('assigned_deck'))
            row['free_quantity'] = 0 if row['in_deck'] else 1
            row['total'] = row['unit_price']
            rows.append(row)
        self.model.replace(rows)
        self.count_label.setText(tr('{count} physical copies').format(count=len(rows)))
        if selected_id is not None:
            for position, row in enumerate(self.model.rows):
                if row['copy_id'] == selected_id:
                    index = self.proxy.mapFromSource(self.model.index(position, 0))
                    if index.isValid():
                        self.table.setCurrentIndex(index)
                        self.table.selectRow(index.row())
                    break

    def _selected_copy(self):
        return self.window._row(self.table.currentIndex())

    def _context_menu(self, point):
        index = self.table.indexAt(point)
        if not index.isValid():
            return
        self.table.setCurrentIndex(index)
        self.table.selectRow(index.row())
        row = self.window._row(index)
        self._show_copy_menu(row, self.table.viewport().mapToGlobal(point))

    def _grid_context_menu(self, row, point):
        self._show_copy_menu(row, point)

    def _show_copy_menu(self, row, point):
        if not row:
            return
        menu = QMenu(self)
        menu.addAction('Edit physical copy…', self.edit_selected)
        delete = menu.addAction('Delete physical copy…', self.delete_selected)
        delete.setEnabled(not bool(row.get('assigned_deck')))
        translate_tree(menu, self.window.language)
        menu.exec(point)

    def edit_selected(self):
        row = self._selected_copy()
        if not row:
            return
        if CopyDetailsDialog(self.window.store, row, self).exec() == QDialog.DialogCode.Accepted:
            self.window.refresh_inventory()

    def delete_selected(self):
        row = self._selected_copy()
        if not row or row.get('assigned_deck'):
            return
        label = row.get('display_name') or row.get('name') or 'this copy'
        if not show_question(self, 'Delete physical copy', f'Delete this physical copy of {label}?'):
            return
        try:
            self.window.store.delete_copy(row['copy_id'])
        except ValueError as error:
            show_warning(self, 'Delete physical copy', str(error))
            return
        self.window.refresh_inventory()

class TrackerWindow(QMainWindow):

    def __init__(self, database_path=DATABASE_PATH, catalog_dir=CATALOG_DIR, image_dir=IMAGE_CACHE_DIR, startup=True, startup_splash=None):
        super().__init__()
        self.startup_splash = startup_splash
        self._set_startup_progress(8, 'Opening local collection…', 'en')
        self.database_path = Path(database_path)
        self.catalog_dir = Path(catalog_dir)
        self.image_dir = Path(image_dir)
        self.store = CollectionStore(self.database_path)
        self.extras = ExtrasStore(self.store)
        self.language = self.store.get_preference('language', 'en')
        if self.language not in {'es', 'en'}:
            self.language = 'en'
        set_language(self.language)
        self._set_startup_progress(28, 'Loading saved preferences…')
        self.deck_store = DeckStore(self.store)
        self.thumb_loader = ThumbnailLoader(self.image_dir, self)
        self.theme = self.store.get_preference('theme', 'dark')
        if self.theme not in {'dark', 'light'}:
            self.theme = 'dark'
        apply_theme(QApplication.instance(), self.theme)
        try:
            self.foil_intensity = int(self.store.get_preference('foil_intensity', '55'))
        except (ValueError, TypeError):
            self.foil_intensity = 55
        set_foil_intensity(self.foil_intensity)
        self.events = Events(self)
        self.events.finished.connect(self._task_finished, Qt.ConnectionType.QueuedConnection)
        self.events.preview.connect(self._show_preview, Qt.ConnectionType.QueuedConnection)
        self.events.progress.connect(self._image_progress, Qt.ConnectionType.QueuedConnection)
        self.events.indexing.connect(self._indexing, Qt.ConnectionType.QueuedConnection)
        self.tasks = set()
        self.closing = False
        self._scanner = None
        self._setup_wizard = None
        self._setup_blur_effect = None
        self._catalog_blur_effect = None
        self._catalog_sync_overlay = None
        self.image_cancel = None
        self.update_cancel = threading.Event()
        self._pending_update = None
        self._update_release = None
        self._manual_app_update = False
        self.preview_cancel = threading.Event()
        self.preview_id = 0
        self._preview_pixmap = None
        self.preview_timer = QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.setInterval(180)
        self.preview_timer.timeout.connect(self._start_preview)
        self.pending_preview = None
        self.setWindowTitle('MTG Card Collection Tracker')
        if ICON_PATH.is_file():
            self.setWindowIcon(QIcon(str(ICON_PATH)))
        self.resize(1200, 760)
        self.setMinimumSize(850, 560)
        self._build_ui()
        self._set_startup_progress(76, 'Preparing the interface…')
        available_languages = self._available_image_languages()
        for filters in (self.catalog_filters, self.inventory_filters, self.deck_panel.card_filters):
            filters.set_available_languages(available_languages)
        self.catalog_filters.languages.changed.connect(self._catalog_languages_changed)
        translate_tree(self, self.language)
        self.network_timer = QTimer(self)
        self.network_timer.setInterval(1000)
        self.network_timer.timeout.connect(self._refresh_network_status)
        self.network_timer.start()
        self._refresh_network_status()
        self.refresh_inventory()
        self._set_startup_progress(94, 'Finishing startup…')
        self._setup_ui_state()
        if startup:
            QTimer.singleShot(0, self._start_after_first_run_check)

    def _set_startup_progress(self, value, message, language=None):
        if self.startup_splash is None:
            return
        self.startup_splash.set_progress(value, tr(message, language or getattr(self, 'language', 'en')))
        QApplication.processEvents()

    def _build_ui(self):
        central = QWidget()
        self.central_widget = central
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(18, 16, 18, 12)
        layout.setSpacing(12)
        topbar = QFrame()
        topbar.setObjectName('topbar')
        header = QHBoxLayout(topbar)
        header.setContentsMargins(14, 10, 14, 10)
        header.setSpacing(8)
        self.logo = QLabel()
        self.logo.setAccessibleName('MTG Card Collection Tracker')
        header.addWidget(self.logo)
        header.addStretch()
        scan = QPushButton('Scan a card…')
        scan.setProperty('role', 'primary')
        scan.clicked.connect(self.open_scanner)
        header.addWidget(scan)
        self.import_button = QToolButton()
        self.import_button.setIconSize(QSize(22, 22))
        self.import_button.setAccessibleName('Import')
        self.import_button.setToolTip('Import a collection or deck')
        self.import_button.clicked.connect(self.import_dialog)
        header.addWidget(self.import_button)
        self.export_button = QToolButton()
        self.export_button.setIconSize(QSize(22, 22))
        self.export_button.setAccessibleName('Export')
        self.export_button.setToolTip('Export collection')
        self.export_button.clicked.connect(self.export_dialog)
        header.addWidget(self.export_button)
        self.tools_button = QToolButton()
        self.tools_button.setText('Tools')
        self.tools_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        tools_menu = QMenu(self.tools_button)
        tools_menu.addAction('Physical copies…', self.open_copy_list)
        tools_menu.addAction('Wishlist and missing cards…', self.open_wishlist)
        tools_menu.addAction('Set completion…', self.open_collection_progress)
        tools_menu.addSeparator()
        tools_menu.addAction('Life and table counters…', self.open_table_tools)
        self.tools_button.setMenu(tools_menu)
        header.addWidget(self.tools_button)
        self.summary = QLabel()
        self.summary.setObjectName('summary')
        header.addWidget(self.summary)
        self.settings = QToolButton()
        self.settings.setAccessibleName('Settings')
        self.settings.setToolTip('Settings')
        self.settings.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        settings_menu = QMenu(self.settings)
        settings_menu.addAction(f'Check for app updates · v{VERSION}…', lambda: self.check_app_update(True))
        settings_menu.addSeparator()
        self.update_button = settings_menu.addAction('Update catalog', lambda: self.update_catalog(force=True))
        settings_menu.addSeparator()
        self.theme_action = settings_menu.addAction('Toggle light / dark theme')
        self.theme_action.setCheckable(True)
        self.theme_action.setChecked(self.theme == 'light')
        self.theme_action.toggled.connect(self._change_theme)
        settings_menu.addSection('Images')
        group = QActionGroup(settings_menu)
        group.setExclusive(True)
        current = self.store.get_preference('image_download_mode', 'ask')
        for label, mode in (('Ask on startup', 'ask'), ('Download all automatically', 'all'), ('Only when viewed', 'on_demand')):
            action = QAction(label, group)
            action.setCheckable(True)
            action.setChecked(mode == current)
            action.triggered.connect(lambda checked=False, m=mode: self._set_image_mode(m))
            settings_menu.addAction(action)
        settings_menu.addAction('Download all images…', self.confirm_images)
        settings_menu.addAction('Bulk download languages…', self._choose_image_languages)
        settings_menu.addAction('Foil effect intensity…', self._foil_settings)
        settings_menu.addSeparator()
        ask_catalog = settings_menu.addAction('Ask if the catalog is missing')
        ask_catalog.setCheckable(True)
        ask_catalog.setChecked(self.store.get_preference('ask_missing_catalog'))
        ask_catalog.toggled.connect(lambda checked: self.store.set_preference('ask_missing_catalog', checked))
        settings_menu.addSeparator()
        language_menu = settings_menu.addMenu('Language')
        language_group = QActionGroup(language_menu)
        language_group.setExclusive(True)
        self.language_actions = {}
        for label, language in (('Spanish', 'es'), ('English', 'en')):
            action = QAction(label, language_group)
            action.setCheckable(True)
            action.setChecked(language == self.language)
            action.triggered.connect(lambda checked=False, value=language: self._change_language(value))
            language_menu.addAction(action)
            self.language_actions[language] = action
        self.settings.setMenu(settings_menu)
        self._refresh_icons()
        header.addWidget(self.settings)
        layout.addWidget(topbar)
        self.network_banner = QFrame()
        self.network_banner.setObjectName('networkBanner')
        banner_layout = QHBoxLayout(self.network_banner)
        banner_layout.setContentsMargins(10, 5, 10, 5)
        message = QLabel('Scryfall is offline. Your collection and saved images are still available.')
        message.setWordWrap(True)
        banner_layout.addWidget(message, 1)
        self.network_retry = QPushButton('Retry connection')
        self.network_retry.clicked.connect(self._retry_network)
        banner_layout.addWidget(self.network_retry)
        layout.addWidget(self.network_banner)
        self.network_banner.hide()
        split = self.split = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(split, 1)
        self.tabs = QTabWidget()
        split.addWidget(self.tabs)
        catalog = QWidget()
        cat_layout = QVBoxLayout(catalog)
        search = QHBoxLayout()
        self.catalog_filters = CardFilters('Name, set, or collector number…')
        self.query, self.color, self.rarity = (self.catalog_filters.query, self.catalog_filters.color, self.catalog_filters.rarity)
        self.catalog_filters.submitted.connect(self.search_catalog)
        search.addWidget(self.catalog_filters, 1)
        button = QPushButton('Search')
        button.setProperty('role', 'primary')
        button.clicked.connect(self.search_catalog)
        search.addWidget(button)
        cat_layout.addLayout(search)
        self.catalog_table, self.catalog_model, self.catalog_proxy = self._table(CATALOG_COLUMNS)
        self.catalog_content = QStackedWidget()
        self.catalog_content.addWidget(self.catalog_table)
        catalog_empty = QWidget()
        catalog_empty_layout = QVBoxLayout(catalog_empty)
        catalog_empty_layout.addStretch(1)
        icon = QLabel('⌕')
        icon.setObjectName('emptyIcon')
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.catalog_empty_title = QLabel('Search the card catalog')
        self.catalog_empty_title.setObjectName('emptyTitle')
        self.catalog_empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.catalog_empty_detail = QLabel('Search by card name, set, or collector number to see individual printings.')
        self.catalog_empty_detail.setObjectName('emptyDetail')
        self.catalog_empty_detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.catalog_empty_detail.setWordWrap(True)
        catalog_empty_layout.addWidget(icon)
        catalog_empty_layout.addWidget(self.catalog_empty_title)
        catalog_empty_layout.addWidget(self.catalog_empty_detail)
        catalog_empty_layout.addStretch(1)
        self.catalog_content.addWidget(catalog_empty)
        self.catalog_content.setCurrentIndex(1)
        cat_layout.addWidget(self.catalog_content, 1)
        self.catalog_more = QPushButton('Load more printings')
        self.catalog_more.clicked.connect(self._load_more_catalog)
        self.catalog_more.hide()
        cat_layout.addWidget(self.catalog_more)
        self.catalog_table.selectionModel().currentRowChanged.connect(self._catalog_selected)
        self.tabs.addTab(catalog, 'Catalog')
        collection = QWidget()
        collection_layout = QVBoxLayout(collection)
        self.inventory_pages = QStackedWidget(collection)
        collection_layout.addWidget(self.inventory_pages)
        self.collection_page = QWidget()
        inv_layout = QVBoxLayout(self.collection_page)
        inv_actions = QHBoxLayout()
        self.inventory_filters = CardFilters('Filter collection…')
        self.inv_query = self.inventory_filters.query
        inv_actions.addWidget(self.inventory_filters, 1)
        self.inventory_actions = QToolButton()
        self.inventory_actions.setText('Actions')
        self.inventory_actions.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        inventory_menu = QMenu(self.inventory_actions)
        for label, callback in (('Add one copy', lambda: self.adjust(1)), ('Remove one copy', lambda: self.adjust(-1)), ('Change finish…', self.change_finish), ('Correct printing…', self.correct_inventory_printing), ('Delete…', self.remove), ('Clear entire collection…', self.clear_inventory)):
            inventory_menu.addAction(label, callback)
        self.inventory_actions.setMenu(inventory_menu)
        inv_actions.addWidget(self.inventory_actions)
        inv_layout.addLayout(inv_actions)
        self.inventory_table, self.inventory_model, self.inventory_proxy = self._table(INVENTORY_COLUMNS, filterable=True)
        inventory_filter = self.inventory_proxy
        assert isinstance(inventory_filter, CardFilterProxy)
        self.inventory_filters.changed.connect(lambda: inventory_filter.set_criteria(self.inventory_filters.values()))
        inventory_filter.set_criteria(self.inventory_filters.values())
        self.inventory_browser = CardBrowser(self.inventory_table, self.thumb_loader)
        self.inventory_filters.changed.connect(self.inventory_browser.rebuild)
        self.inventory_browser.set_empty_state(
            'Your collection is empty', 'Search the catalog, scan a card, or import your collection to get started.',
            'No cards match these filters', 'Clear a filter or try a different search.',
            (('Search catalog', 'catalog'), ('Scan a card…', 'scanner'), ('Import collection…', 'import')),
        )
        self.inventory_browser.empty_action.connect(self._collection_empty_action)
        inv_layout.addWidget(self.inventory_browser, 1)
        self.inventory_table.selectionModel().currentRowChanged.connect(self._inventory_selected)
        self.inventory_table.doubleClicked.connect(lambda _index: self.open_copy_list(self._row(self.inventory_table.currentIndex())))
        self._install_card_menu(self.catalog_table, 'catalog')
        self._install_card_menu(self.inventory_table, 'inventory')
        self.inventory_browser.grid.context_row.connect(lambda row, point: self._card_menu(row, point, 'inventory'))
        self.inventory_browser.grid.activated.connect(lambda row: self.open_copy_list(row))
        self.inventory_pages.addWidget(self.collection_page)
        self.copy_view = CopyListView(self, self.inventory_pages)
        self.copy_view.back_requested.connect(self._show_collection_page)
        self.inventory_pages.addWidget(self.copy_view)
        self.tabs.addTab(collection, 'My collection')
        self.deck_panel = DeckPanel(self.store, self.thumb_loader)
        self.deck_panel.preview.connect(self._deck_preview)
        self.deck_panel.changed.connect(self._decks_changed)
        self.tabs.addTab(self.deck_panel, 'Decks')
        preview_sidebar = self.preview_sidebar = QWidget()
        preview_sidebar.setMinimumWidth(235)
        preview_sidebar.setMaximumWidth(370)
        sidebar_layout = self.preview_sidebar_layout = QVBoxLayout(preview_sidebar)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        preview = self.preview_frame = QScrollArea()
        preview.setObjectName('preview')
        preview.setWidgetResizable(True)
        sidebar_layout.addWidget(preview)
        preview_contents = QWidget()
        preview_contents.setObjectName('previewContents')
        preview.setWidget(preview_contents)
        side = QVBoxLayout(preview_contents)
        side.addWidget(QLabel('Preview'))
        self.preview_image = PreviewLabel('Select a card')
        self.preview_image.setCursor(Qt.CursorShape.PointingHandCursor)
        self.preview_image.clicked.connect(self.open_card_viewer)
        self.preview_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_image.setFixedSize(190, 266)
        self.preview_image.setObjectName('image')
        side.addWidget(self.preview_image, 0, Qt.AlignmentFlag.AlignHCenter)
        self.caption = QLabel()
        self.caption.setWordWrap(True)
        side.addWidget(self.caption)
        self.add_box = QWidget()
        form = QFormLayout(self.add_box)
        self.finish = QComboBox()
        self.finish.currentTextChanged.connect(self._catalog_finish_changed)
        self.quantity = QSpinBox()
        self.quantity.setRange(1, 9999)
        form.addRow('Finish', self.finish)
        form.addRow('Quantity', self.quantity)
        add = QPushButton('Add to collection')
        add.setProperty('role', 'primary')
        add.clicked.connect(self.add_selected)
        form.addRow(add)
        self.add_box.hide()
        side.addWidget(self.add_box)
        side.addStretch()
        split.addWidget(preview_sidebar)
        split.setStretchFactor(0, 1)
        split.setSizes([900, 260])
        self.tabs.currentChanged.connect(self._tab_changed)
        footer = QHBoxLayout()
        self.status = QLabel('Ready')
        self.status.setObjectName('status')
        self.status.setWordWrap(True)
        footer.addWidget(self.status, 1)
        self.download_indicator = DownloadIndicator(self)
        layout.addWidget(self.download_indicator)
        self.cancel_button = QPushButton('Cancel download')
        self.cancel_button.clicked.connect(self.cancel_images)
        self.cancel_button.hide()
        footer.addWidget(self.cancel_button)
        self.update_cancel_button = QPushButton('Cancel update')
        self.update_cancel_button.clicked.connect(self.update_cancel.set)
        self.update_cancel_button.hide()
        footer.addWidget(self.update_cancel_button)
        layout.addLayout(footer)

    def _change_language(self, language):
        self.language = 'en' if language == 'en' else 'es'
        self.store.set_preference('language', self.language)
        set_language(self.language)
        translate_tree(self, self.language)
        self.catalog_model.retranslate()
        self.inventory_model.retranslate()
        for code, action in self.language_actions.items():
            action.setChecked(code == self.language)
        for header in self._headers().values():
            header.viewport().update()
        self.refresh_inventory()
        self.deck_panel.refresh_overview()
        if self.deck_panel.current_id is not None:
            self.deck_panel.refresh_detail()
        translate_tree(self, self.language)

    def _collection_empty_action(self, action):
        if action == 'catalog':
            self.tabs.setCurrentIndex(0)
            self.catalog_filters.query.setFocus()
        elif action == 'scanner':
            self.open_scanner()
        elif action == 'import':
            self.import_dialog()

    def _table(self, columns, filterable=False, parent=None):
        owner = parent or self
        source = CardTableModel(columns, owner)
        proxy = CardFilterProxy(owner) if filterable else QSortFilterProxyModel(owner)
        proxy.setSourceModel(source)
        proxy.setSortRole(SORT_ROLE)
        proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        table = QTableView(owner)
        table.setModel(proxy)
        table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        table.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        table.setAlternatingRowColors(True)
        table.setSortingEnabled(True)
        table.setShowGrid(False)
        table.verticalHeader().setDefaultSectionSize(39)
        table.verticalHeader().hide()
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(True)
        header.setSectionsMovable(True)
        header.setMinimumSectionSize(48)
        header.setDefaultSectionSize(105)
        for column, (key, _title) in enumerate(columns):
            table.setColumnWidth(column, 300 if key in {'name', 'display_name'} else 120 if key in {'deck_usage', 'location', 'date_added'} else 88 if key == 'color_identity' else 105)
        for column, (key, _title) in enumerate(columns):
            if key == 'color_identity':
                table.setItemDelegateForColumn(column, ColorDelegate(table))
        return (table, source, proxy)

    def open_scanner(self):
        if self._scanner is not None:
            self._show_scanner()
            return
        signature = self._image_download_signature()
        if signature and self.store.get_preference('images_complete_catalog', '') == signature:
            self._show_scanner()
            return
        self._request_image_estimate('scanner_estimate')

    def _show_scanner(self):
        if self._scanner is None:
            from scanner_ui import ScannerDialog
            scanner = ScannerDialog(self.store, self.database_path, self.image_dir, self)
            self._scanner = scanner
            scanner.inventory_changed.connect(self.refresh_inventory)

            def finished(_result):
                self._scanner = None
                scanner.deleteLater()
            scanner.finished.connect(finished)
        self._scanner.show()
        self._scanner.raise_()
        self._scanner.activateWindow()

    def _headers(self):
        return {'catalog': self.catalog_table.horizontalHeader(), 'inventory': self.inventory_table.horizontalHeader(), 'decks': self.deck_panel.deck_list.header(), 'deck_cards': self.deck_panel.card_list.header()}

    def _setup_ui_state(self):
        self._state_timer = QTimer(self)
        self._state_timer.setSingleShot(True)
        self._state_timer.setInterval(500)
        self._state_timer.timeout.connect(self._save_ui_state)
        self._alignment_timer = QTimer(self)
        self._alignment_timer.setSingleShot(True)
        self._alignment_timer.timeout.connect(self._align_preview)
        self.preview_sidebar.installEventFilter(self)
        self.tabs.installEventFilter(self)
        self._restore_ui_state()
        for header in self._headers().values():
            header.setStretchLastSection(True)
        self.inventory_browser.set_theme(self.theme)
        self.deck_panel.set_theme(self.theme)
        self.catalog_filters.set_theme(self.theme)
        self.inventory_filters.set_theme(self.theme)
        for filters in (self.catalog_filters, self.inventory_filters, self.deck_panel.card_filters):
            filters.changed.connect(self._queue_state_save)
        self.deck_panel.deck_query.textChanged.connect(self._queue_state_save)
        for stack in (self.inventory_browser.stack, self.deck_panel.stack, self.deck_panel.overview_stack, self.deck_panel.detail_stack):
            stack.currentChanged.connect(self._view_changed)
        self.tabs.currentChanged.connect(self._view_changed)
        self.split.splitterMoved.connect(self._view_changed)
        for header in self._headers().values():
            header.setSectionsMovable(True)
            header.sectionResized.connect(self._queue_state_save)
            header.sectionMoved.connect(self._queue_state_save)
            header.sortIndicatorChanged.connect(self._queue_state_save)
            header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            header.customContextMenuRequested.connect(lambda point, h=header: self._column_menu(h, point))
        self._schedule_alignment()

    def _column_menu(self, header, point):
        menu = QMenu(self)
        model = header.model()
        if model is None:
            return
        visible = sum((not header.isSectionHidden(i) for i in range(header.count())))
        for column in range(header.count()):
            title = model.headerData(column, header.orientation(), Qt.ItemDataRole.DisplayRole)
            action = menu.addAction(str(title or f'Columna {column + 1}'))
            action.setCheckable(True)
            shown = not header.isSectionHidden(column)
            action.setChecked(shown)
            action.setEnabled(not shown or visible > 1)
            action.toggled.connect(lambda checked, c=column: self._set_column_visible(header, c, checked))
        translate_tree(menu, self.language)
        menu.exec(header.mapToGlobal(point))

    def _set_column_visible(self, header, column, visible):
        header.setSectionHidden(column, not visible)
        self._queue_state_save()

    def _restore_ui_state(self):
        try:
            raw = self.store.get_preference('ui_state', '')
            state = json.loads(raw) if raw else {}
            if not isinstance(state, dict):
                return
            if state.get('geometry'):
                self.restoreGeometry(decode_state(state['geometry']))
            if state.get('splitter'):
                self.split.restoreState(decode_state(state['splitter']))
            for key, header in self._headers().items():
                if state.get('headers', {}).get(key):
                    header.restoreState(decode_state(state['headers'][key]))
            for key, filters in (('catalog', self.catalog_filters), ('inventory', self.inventory_filters), ('deck_cards', self.deck_panel.card_filters)):
                values = state.get('filters', {}).get(key)
                if isinstance(values, dict):
                    filters.restore(values)
            self.deck_panel.deck_query.setText(str(state.get('deck_query', '')))
            self.inventory_browser.set_mode(bool(state.get('inventory_grid', False)))
            self.deck_panel._overview_mode(bool(state.get('decks_grid', False)))
            self.deck_panel._detail_mode(bool(state.get('deck_grid', False)))
            deck_id = state.get('deck_id')
            if isinstance(deck_id, int) and self.deck_store.deck(deck_id):
                self.deck_panel.current_id = deck_id
                self.deck_panel.stack.setCurrentIndex(1)
                self.deck_panel.refresh_detail()
            self.tabs.setCurrentIndex(max(0, min(2, int(state.get('tab', 0)))))
            catalog_filter_values = self.catalog_filters.values()
            if any((value for key, value in catalog_filter_values.items() if key != 'languages')) or catalog_filter_values['languages'] is not None:
                self.search_catalog()
        except (ValueError, TypeError, AttributeError, UnicodeError):
            return

    def _queue_state_save(self, *_args):
        if hasattr(self, '_state_timer') and (not self.closing):
            self._state_timer.start()

    def _save_ui_state(self):
        if not hasattr(self, '_state_timer'):
            return
        self._state_timer.stop()
        state = {'geometry': encode_state(self.saveGeometry()), 'splitter': encode_state(self.split.saveState()), 'headers': {key: encode_state(header.saveState()) for key, header in self._headers().items()}, 'filters': {'catalog': self.catalog_filters.values(), 'inventory': self.inventory_filters.values(), 'deck_cards': self.deck_panel.card_filters.values()}, 'deck_query': self.deck_panel.deck_query.text(), 'inventory_grid': self.inventory_browser.grid_mode, 'decks_grid': self.deck_panel.overview_grid_mode, 'deck_grid': self.deck_panel.detail_grid_mode, 'deck_id': self.deck_panel.current_id, 'tab': self.tabs.currentIndex()}
        self.store.set_preference('ui_state', json.dumps(state, ensure_ascii=False))

    def _view_changed(self, *_args):
        self._schedule_alignment()
        self._queue_state_save()

    def _schedule_alignment(self):
        if hasattr(self, '_alignment_timer') and (not self.closing):
            self._alignment_timer.start(0)

    def _left_frame_geometry(self):
        """Return the visible tab pane border, excluding the tab bar."""
        option = QStyleOptionTabWidgetFrame()
        self.tabs.initStyleOption(option)
        rect = self.tabs.style().subElementRect(QStyle.SubElement.SE_TabWidgetTabPane, option, self.tabs)
        return QRect(self.tabs.mapToGlobal(rect.topLeft()), rect.size())

    def _align_preview(self):
        if not self.tabs.isVisible() or not self.preview_sidebar.isVisible():
            return
        frame = self._left_frame_geometry()
        top = max(0, self.preview_sidebar.mapFromGlobal(frame.topLeft()).y())
        bottom = max(0, self.preview_sidebar.height() - top - frame.height())
        margins = self.preview_sidebar_layout.contentsMargins()
        if margins.top() != top or margins.bottom() != bottom:
            self.preview_sidebar_layout.setContentsMargins(0, top, 0, bottom)

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.LayoutRequest):
            self._schedule_alignment()
        return super().eventFilter(watched, event)

    def showEvent(self, event):
        super().showEvent(event)
        self._schedule_alignment()

    def moveEvent(self, event):
        super().moveEvent(event)
        self._queue_state_save()

    def _refresh_icons(self):
        self.logo.setPixmap(mono_icon('logo', self.theme).pixmap(QSize(40, 40)))
        self.import_button.setIcon(mono_icon('import', self.theme))
        self.export_button.setIcon(mono_icon('export', self.theme))
        self.settings.setIcon(mono_icon('settings', self.theme))
        self.settings.setIconSize(QSize(26, 26))
        self.theme_action.setIcon(mono_icon('theme', self.theme))

    def _change_theme(self, light):
        self.theme = 'light' if light else 'dark'
        self.store.set_preference('theme', self.theme)
        apply_theme(QApplication.instance(), self.theme)
        self._refresh_icons()
        self.inventory_browser.set_theme(self.theme)
        self.deck_panel.set_theme(self.theme)
        self.catalog_filters.set_theme(self.theme)
        self.inventory_filters.set_theme(self.theme)

    def _foil_settings(self):
        value, ok = QInputDialog.getInt(self, tr('Foil brightness'), tr('Intensity (0–100)'), self.foil_intensity, 0, 100)
        if ok:
            self.foil_intensity = value
            self.store.set_preference('foil_intensity', str(value))
            set_foil_intensity(value)
            for grid in self.findChildren(ImageGrid):
                grid.viewport().update()

    def open_card_viewer(self):
        if self.tabs.currentIndex() == 1 and self.inventory_pages.currentWidget() is self.copy_view:
            row = self.copy_view._selected_copy()
        elif self.tabs.currentIndex() == 2:
            row = self.deck_panel.current_row
        else:
            table = self.catalog_table if self.tabs.currentIndex() == 0 else self.inventory_table
            row = self._row(table.currentIndex())
        if not row:
            return
        finish = row.get('finish') or (self.finish.currentText() if self.tabs.currentIndex() == 0 else '')
        origin_rect = QRect(self.preview_image.mapToGlobal(QPoint(0, 0)), self.preview_image.size())
        viewer = CardViewer(
            self, row['card_id'], self.image_dir, self._preview_pixmap,
            foil=finish == 'Foil', double_faced=' // ' in str(row.get('name') or ''),
            origin_rect=origin_rect,
        )
        self._viewer = viewer
        viewer.finished.connect(lambda _result: setattr(self, '_viewer', None))
        viewer.showFullScreen()

    @staticmethod
    def _row(index):
        return index.data(ROW_ROLE) if index.isValid() else None

    def search_catalog(self):
        filters = self.catalog_filters.values()
        query, color, rarity = (filters['query'], filters['color'], filters['rarity'])
        if not any((value for key, value in filters.items() if key != 'languages')) and filters['languages'] is None:
            self._catalog_search = None
            self.catalog_model.replace([])
            self.catalog_content.setCurrentIndex(1)
            self.catalog_empty_title.setText(tr('Search the card catalog'))
            self.catalog_empty_detail.setText(tr('Search by card name, set, or collector number to see individual printings.'))
            self.catalog_more.hide()
            set_widget_text(self.status, 'Enter a search or choose a filter.')
            return
        self._catalog_search = filters
        rows = self.store.search_cards(query, color=color, rarity=rarity, edition=filters['edition'], finish=filters['finish'], usage=filters['usage'], limit=500, offset=0, languages=filters['languages'])
        self.catalog_model.replace(self._with_deck_usage(rows))
        self.catalog_content.setCurrentIndex(0 if rows else 1)
        self.catalog_empty_title.setText(tr('No matching printings'))
        self.catalog_empty_detail.setText(tr('Try a different name or remove one or more filters.'))
        self.catalog_more.setVisible(len(rows) == 500)
        set_widget_text(self.status, f'{len(rows)} printings loaded' + (' · more available' if len(rows) == 500 else ''))
        if rows:
            self.catalog_table.selectRow(0)

    def _catalog_languages_changed(self, _languages):
        if getattr(self, '_catalog_search', None) is not None:
            self.search_catalog()

    def _load_more_catalog(self):
        filters = getattr(self, '_catalog_search', None)
        if not filters:
            return
        rows = self.store.search_cards(filters['query'], color=filters['color'], rarity=filters['rarity'], edition=filters['edition'], finish=filters['finish'], usage=filters['usage'], limit=500, offset=len(self.catalog_model.rows), languages=filters['languages'])
        self.catalog_model.append(self._with_deck_usage(rows))
        if self.catalog_model.rows:
            self.catalog_content.setCurrentIndex(0)
        self.catalog_more.setVisible(len(rows) == 500)
        count = len(self.catalog_model.rows)
        set_widget_text(self.status, f'{count} printings loaded' + (' · more available' if len(rows) == 500 else ''))

    def refresh_inventory(self):
        if self.deck_store.reconcile():
            self.catalog_model.replace(self._with_deck_usage(self.catalog_model.rows))
            if self.deck_panel.current_id is None:
                self.deck_panel.refresh_overview()
            else:
                self.deck_panel.refresh_detail()
        selected = self._row(self.inventory_table.currentIndex())
        selected_key = (selected['card_id'], selected['finish']) if selected else None
        rows = self._with_deck_usage(self.store.inventory())
        copies = 0
        total = 0.0
        missing = 0
        for row in rows:
            copies += row['quantity']
            row['total'] = None if row['unit_price'] is None else row['unit_price'] * row['quantity']
            if row['total'] is None:
                missing += row['quantity']
            else:
                total += row['total']
        self.inventory_model.replace(rows)
        if selected_key:
            proxy = self.inventory_proxy
            for i, row in enumerate(self.inventory_model.rows):
                if (row['card_id'], row['finish']) == selected_key:
                    index = proxy.mapFromSource(self.inventory_model.index(i, 0))
                    if index.isValid():
                        self.inventory_table.setCurrentIndex(index)
                        self.inventory_table.selectRow(index.row())
                    break
        set_widget_text(self.summary, f'{copies:,} copies  ·  ${total:,.2f}' + (f'  ·  {missing} without a price' if missing else ''))
        if hasattr(self, 'copy_view'):
            self.copy_view.refresh()

    def _with_deck_usage(self, rows):
        usage = self.deck_store.usage()
        result = []
        for source in rows:
            row = dict(source)
            finishes = (row['finish'],) if 'finish' in row else ('Normal', 'Foil')
            entries = [entry for finish in finishes for entry in usage.get((row['card_id'], finish), [])]
            row['in_deck'] = bool(entries)
            if 'quantity' in row:
                row['free_quantity'] = max(0, row['quantity'] - sum((q for _name, q, proxy in entries if not proxy)))
            row['deck_usage'] = ', '.join((f'{name} ×{qty}' + (' (proxy)' if proxy else '') for name, qty, proxy in entries)) or '—'
            result.append(row)
        return result

    def _install_card_menu(self, table, source):
        table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

        def show(point):
            index = table.indexAt(point)
            if not index.isValid():
                return
            table.setCurrentIndex(index)
            table.selectRow(index.row())
            self._card_menu(self._row(index), table.viewport().mapToGlobal(point), source)
        table.customContextMenuRequested.connect(show)

    def _card_menu(self, row, point, source):
        if not row:
            return
        menu = QMenu(self)
        menu.addAction('View card full size', self.open_card_viewer)
        if source == 'inventory':
            menu.addAction('Add one copy', lambda: self.adjust(1))
            menu.addAction('Remove one copy', lambda: self.adjust(-1))
            menu.addAction('View physical copies…', lambda: self.open_copy_list(row))
            menu.addAction('Change finish…', self.change_finish)
            menu.addAction('Correct printing…', self.correct_inventory_printing)
            menu.addAction('Add to a deck…', lambda: self.deck_panel.add_from_card(row))
            menu.addSeparator()
            menu.addAction('Delete…', self.remove)
        else:
            menu.addAction('Add to collection', self.add_selected)
            menu.addAction('Add to a deck…', lambda: self.deck_panel.add_from_card(row))
        translate_tree(menu, self.language)
        menu.exec(point)

    def _decks_changed(self):
        self.refresh_inventory()
        self.catalog_model.replace(self._with_deck_usage(self.catalog_model.rows))

    def open_copy_list(self, row=None):
        if not isinstance(row, dict):
            row = None
        self.copy_view.set_scope(row)
        self.inventory_pages.setCurrentWidget(self.copy_view)
        selected = self.copy_view._selected_copy()
        if selected is None and self.copy_view.proxy.rowCount():
            first = self.copy_view.proxy.index(0, 0)
            self.copy_view.table.setCurrentIndex(first)
            self.copy_view.table.selectRow(first.row())
            selected = self.copy_view._selected_copy()
        if selected:
            self._queue_preview(selected)
        elif row:
            self._queue_preview(row)
        else:
            self._clear_preview()

    def _show_collection_page(self):
        self.inventory_pages.setCurrentWidget(self.collection_page)

    def open_wishlist(self):
        WishlistDialog(self.store, self.extras, self).exec()

    def open_collection_progress(self):
        CollectionProgressDialog(self.store, self).exec()

    def open_table_tools(self):
        TableToolsDialog(self).exec()

    def _deck_preview(self, row):
        if self.tabs.currentIndex() == 2:
            if row:
                self._queue_preview(row)
            else:
                self._clear_preview()

    def _catalog_selected(self, current, _previous):
        if self.tabs.currentIndex() != 0:
            return
        row = self._row(current)
        if row:
            self.add_box.show()
            self.finish.clear()
            if row['nonfoil_available']:
                self.finish.addItem('Normal')
            if row['foil_available']:
                self.finish.addItem('Foil')
            self.quantity.setValue(1)
            self._queue_preview(dict(row, finish=self.finish.currentText()))
        else:
            self.add_box.hide()

    def _catalog_finish_changed(self, finish):
        if self.tabs.currentIndex() == 0 and self.catalog_table.currentIndex().isValid():
            row = self._row(self.catalog_table.currentIndex())
            if row:
                self._queue_preview(dict(row, finish=finish))

    def _inventory_selected(self, current, _previous):
        if self.tabs.currentIndex() == 1 and (row := self._row(current)):
            self._queue_preview(row)

    def _tab_changed(self, index):
        self.add_box.setVisible(index == 0 and self.catalog_table.currentIndex().isValid())
        if index == 2:
            if self.deck_panel.current_id is None:
                self.deck_panel.refresh_overview()
            else:
                self.deck_panel.refresh_detail()
                self.deck_panel.fetch()
            row = self.deck_panel.current_row
            if row:
                self._queue_preview(row)
                return
            self._clear_preview()
            return
        table = self.catalog_table if index == 0 else self.inventory_table
        row = self._row(table.currentIndex())
        if row:
            if index == 0:
                self._catalog_selected(table.currentIndex(), QModelIndex())
            else:
                self._queue_preview(row)
        else:
            self._clear_preview()

    def _clear_preview(self):
        self.preview_cancel.set()
        self.preview_timer.stop()
        self.preview_id += 1
        self._preview_pixmap = None
        self.preview_image.set_foil(False)
        set_widget_text(self.preview_image, 'Select a card')
        self.caption.clear()
        if self.tabs.currentIndex() == 0:
            self.add_box.hide()

    def _queue_preview(self, row):
        self.preview_cancel.set()
        self.preview_cancel = threading.Event()
        self.preview_id += 1
        self._preview_pixmap = None
        self.preview_image.set_foil(row.get('finish') == 'Foil')
        self.pending_preview = (self.preview_id, row['card_id'], self.preview_cancel)
        set_widget_text(self.preview_image, 'Loading image…')
        lines = [f'{row.get('display_name') or row['name']} · {row['set_code']} {row['collector_number']}']
        if row.get('rarity'):
            lines.append(f'{tr('Rarity')} · {tr(row['rarity'])}')
        if row.get('finish'):
            lines.append(f'Finish · {row['finish']}')
        owned = self.store.connection.execute('SELECT finish, quantity FROM inventory WHERE card_id=? ORDER BY finish', (row['card_id'],)).fetchall()
        if owned:
            lines.append('Collection · ' + ', '.join((f'{r['quantity']} {r['finish']}' for r in owned)))
        if 'quantity' in row:
            lines.append(f'Copies in this view · {row['quantity']}')
        card = self.store.get_card(row['card_id'])
        price = row.get('unit_price')
        if price is None and card:
            price = card['price_foil_usd' if row.get('finish') == 'Foil' else 'price_usd']
        if price is not None:
            lines.append(f'{tr("Unit price")} · ${price:.2f}')
        usage = self.store.connection.execute('SELECT k.name, SUM(d.quantity) AS qty FROM deck_cards d JOIN decks k ON k.id=d.deck_id\n               WHERE d.card_id=? GROUP BY k.id ORDER BY k.name', (row['card_id'],)).fetchall()
        if usage:
            lines.append('Decks · ' + ', '.join((f'{r['name']} ×{r['qty']}' for r in usage)))
        set_widget_text(self.caption, '\n'.join(lines))
        self.preview_timer.start()

    def _start_preview(self):
        if self.pending_preview is None:
            return
        request_id, card_id, cancel = self.pending_preview

        def worker():
            try:
                data = load_preview(card_id, self.image_dir, cancel)
                error = None
            except Exception as exc:
                data, error = (None, str(exc))
            if not cancel.is_set():
                try:
                    self.events.preview.emit(request_id, data, error)
                except RuntimeError:
                    pass
        threading.Thread(target=worker, daemon=True).start()

    @Slot(int, object, object)
    def _show_preview(self, request_id, data, error):
        if request_id != self.preview_id or self.closing:
            return
        pixmap = QPixmap()
        if error or not data or (not pixmap.loadFromData(data)):
            self._preview_pixmap = None
            set_widget_text(self.preview_image, 'Image unavailable')
            self.preview_image.setToolTip(tr(str(error) if error else 'Could not read image.'))
            return
        self.preview_image.setToolTip('')
        self._preview_pixmap = pixmap
        self._scale_preview()

    def _scale_preview(self):
        if self._preview_pixmap is not None and (not self._preview_pixmap.isNull()):
            self.preview_image.setPixmap(self._preview_pixmap.scaled(self.preview_image.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'preview_image'):
            self._scale_preview()
        if self._catalog_sync_overlay is not None:
            self._catalog_sync_overlay.setGeometry(self.central_widget.geometry())
            self._catalog_sync_overlay.raise_()
        self._schedule_alignment()
        self._queue_state_save()

    def _run(self, name, function):
        if name in self.tasks or self.closing:
            return
        self.tasks.add(name)

        def worker():
            try:
                result = function()
            except Exception as error:
                self.events.finished.emit(name, None, str(error))
            else:
                self.events.finished.emit(name, result, None)
        threading.Thread(target=worker, daemon=True).start()

    def check_app_update(self, manual=True):
        if self.tasks & {'app_update_check', 'app_update_download'}:
            return
        self._manual_app_update = manual
        if manual:
            set_widget_text(self.status, 'Checking for a new app version…')
        self._run('app_update_check', check_for_update)

    def _offer_app_update(self, release):
        if release is None:
            if self._manual_app_update:
                show_information(self, 'Updates', f'You already have version {VERSION}.')
            return
        if not self._manual_app_update and self.store.get_preference('skipped_app_version', '') == release.version:
            return
        self._update_release = release
        can_install = bool(getattr(sys, 'frozen', False) and release.asset)
        dialog = QMessageBox(self)
        dialog.setWindowTitle('Update available')
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        notes = release.notes[:2500].strip()
        dialog.setText(f'Version available {release.version}. Your version is {VERSION}.')
        if notes:
            dialog.setInformativeText(notes)
        action = dialog.addButton('Download update' if can_install else 'Open download page', QMessageBox.ButtonRole.AcceptRole)
        skip = dialog.addButton('Skip this version', QMessageBox.ButtonRole.ActionRole)
        dialog.addButton('Later', QMessageBox.ButtonRole.RejectRole)
        translate_tree(dialog, self.language)
        dialog.exec()
        if dialog.clickedButton() == skip:
            self.store.set_preference('skipped_app_version', release.version)
        elif dialog.clickedButton() == action:
            if not can_install:
                QDesktopServices.openUrl(QUrl(release.page))
                return
            self.update_cancel = threading.Event()
            cancel = self.update_cancel
            self.update_cancel_button.show()
            set_widget_text(self.status, 'Downloading and verifying update…')
            self._run('app_update_download', lambda: download_update(release, APP_DATA_DIR / 'updates', cancel))

    def _offer_install_update(self, path):
        release = self._update_release
        if release is None:
            return
        if sys.platform == 'linux' and (not can_install_deb()):
            answer = show_question(self, 'Verified update', 'Open the package with your system software manager to install it.', QMessageBox.StandardButton.Open | QMessageBox.StandardButton.Cancel)
            if answer == QMessageBox.StandardButton.Open:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
            return
        answer = show_question(self, 'Verified update', 'The update is ready. The app will close to install it and reopen afterward. Your collection and decks will be kept. Linux may request system authorization. Continue?', QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._pending_update = (path, release.digest, release.size)
        if not self.close() and (not self.closing):
            self._pending_update = None

    def _launch_pending_update(self):
        if self._pending_update:
            try:
                launch_install(*self._pending_update)
            except Exception as error:
                show_warning(None, 'Could not start installation', str(error))

    def _refresh_network_status(self):
        self.network_banner.setVisible(network_failed())
        self.network_retry.setEnabled('connection' not in self.tasks)

    def _retry_network(self):
        self.network_retry.setEnabled(False)
        self._run('connection', lambda: get_bulk_metadata(force=True))

    def _start_after_first_run_check(self):
        state = self.store.get_preference('initial_setup_complete', None)
        if state is None:
            existing_keys = {row[0] for row in self.store.connection.execute("SELECT key FROM app_meta WHERE key IN ('language','ui_state','catalog_signature','image_download_mode')")}
            has_existing_data = bool(existing_keys or self.store.card_count() or self.store.connection.execute('SELECT 1 FROM inventory LIMIT 1').fetchone() or self.store.connection.execute('SELECT 1 FROM decks LIMIT 1').fetchone())
            if has_existing_data:
                self.store.set_preference('initial_setup_complete', True)
                state = '1'
        if state == '1':
            self._startup()
            if getattr(sys, 'frozen', False):
                QTimer.singleShot(5000, lambda: self.check_app_update(False))
            return
        self._show_initial_setup()

    def _show_initial_setup(self):
        self.central_widget.setEnabled(False)
        self._setup_blur_effect = QGraphicsBlurEffect(self.central_widget)
        self._setup_blur_effect.setBlurRadius(13)
        self.central_widget.setGraphicsEffect(self._setup_blur_effect)
        available = self._available_image_languages() or sorted(LANGUAGE_NAMES)
        wizard = FirstRunWizard(available, self.language, self)
        self._setup_wizard = wizard
        wizard.language_changed.connect(self._preview_setup_language)
        wizard.preparation_requested.connect(self._start_initial_preparation)
        wizard.finished.connect(self._initial_setup_closed)
        wizard.open()

    def _preview_setup_language(self, language):
        self.language = 'en' if language == 'en' else 'es'
        set_language(self.language)
        translate_tree(self, self.language)
        for code, action in self.language_actions.items():
            action.setChecked(code == self.language)

    def _remove_setup_blur(self):
        if self._setup_blur_effect is not None:
            self.central_widget.setGraphicsEffect(None)
            self._setup_blur_effect = None
        self.central_widget.setEnabled(True)

    def _start_initial_preparation(self, options):
        self.language = options['language']
        set_language(self.language)
        self.store.set_preference('language', self.language)
        self.store.set_preference('image_download_mode', options['image_mode'])
        selected_card_languages = sorted({str(code).lower() for code in options['image_languages'] if code})
        self.store.set_preference('image_download_languages', ','.join(selected_card_languages))
        self.store.set_preference('card_filter_languages', ','.join(selected_card_languages))
        self.store.set_preference('scanner_filter_languages', ','.join(selected_card_languages))
        for filters in (self.catalog_filters, self.deck_panel.card_filters):
            filters.languages.set_selected_languages(selected_card_languages)
        self.store.set_preference('theme', options['theme'])
        self.store.set_preference('scanner_stabilize', options['scanner_stabilize'])
        self._change_theme(options['theme'] == 'light')
        self._preview_setup_language(self.language)
        wizard = self._setup_wizard
        if wizard is None:
            return
        self.tasks.add('initial_setup')

        def worker():
            try:
                result = self._prepare_initial_setup(options, wizard.preparation_progress.emit)
                error = None
            except Exception as exception:
                result, error = (None, str(exception))
            wizard.preparation_finished.emit(result, error)
        threading.Thread(target=worker, daemon=True).start()

    def _prepare_initial_setup(self, options, report):
        warnings = []
        report(2, tr('Checking the local catalog…', self.language))
        compact_cache(self.image_dir)
        paths = catalog_files(self.catalog_dir)
        local_path = max(paths, key=lambda path: _catalog_timestamp(path) or datetime.min.replace(tzinfo=timezone.utc)) if paths else None
        try:
            path, _count, updated = update_catalog(force=False, output_dir=self.catalog_dir)
            report(18, tr('Card catalog ready to sync…', self.language))
        except Exception as error:
            path = local_path
            if path is None:
                warnings.append(tr('Could not download the Scryfall catalog', self.language) + f': {tr(str(error), self.language)}')
            else:
                warnings.append(tr('Could not check for a catalog update', self.language) + f': {tr(str(error), self.language)}')
        if path is not None:
            report(22, tr('Syncing the local catalog…', self.language))
            store = CollectionStore(self.database_path)
            try:
                store.sync_catalog(path)
                card_total = store.card_count()
                selected = set(options['image_languages'])
                selected_total = store.connection.execute('SELECT COUNT(*) FROM cards WHERE lower(lang) IN (' + ','.join(('?' for _ in selected)) + ')', sorted(selected)).fetchone()[0] if selected else 0
            finally:
                store.close()
            report(30, tr('Local catalog ready.', self.language))
        else:
            card_total = 0
            selected_total = 0
        if options['image_mode'] == 'all' and selected_total:
            estimate = estimate_images(self.database_path, self.image_dir, set(options['image_languages']))
            if estimate['missing']:
                report(31, tr('Downloading selected images…', self.language))
                download_error = threading.Event()

                def image_progress(done, total, downloaded, skipped, failed):
                    percent = 31 + int(48 * done / max(total, 1))
                    report(percent, tr('Downloading images', self.language) + f' · {done:,}/{total:,} · {downloaded:,} {tr('new', self.language)}')
                result = download_all_images(self.image_dir, image_progress, download_error, total_hint=estimate['total'], languages=set(options['image_languages']))
                if result['failed'] or result['offline'] or result['restricted']:
                    warnings.append(tr('The image download did not finish completely.', self.language))
            else:
                report(79, tr('The selected images are already cached.', self.language))
        else:
            report(79, tr('Bulk image download was skipped.', self.language))
        total_images = indexable_count(self.image_dir)
        report(80, tr('Preparing the local visual index…', self.language))
        if total_images:
            cancel = threading.Event()

            def index_progress(count, message):
                fraction = min(1.0, count / max(total_images, 1))
                report(80 + int(19 * fraction), tr(message, self.language))
            build_index(self.image_dir, self.database_path, cancel, index_progress, continuous=False)
        report(100, tr('Setup finished.', self.language))
        return {'warnings': warnings, 'catalog_count': card_total}

    def _initial_setup_closed(self, result):
        wizard = self._setup_wizard
        if wizard is None:
            return
        if 'initial_setup' in self.tasks:
            self.tasks.discard('initial_setup')
        accepted = result == QDialog.DialogCode.Accepted and wizard.preparation_complete
        self._setup_wizard = None
        self._remove_setup_blur()
        if accepted:
            self.store.set_preference('initial_setup_complete', True)
            self.refresh_inventory()
            warnings = wizard.preparation_page.details.text()
            set_widget_text(self.status, warnings or tr('Setup complete.', self.language))
            if getattr(sys, 'frozen', False):
                QTimer.singleShot(5000, lambda: self.check_app_update(False))
        else:
            QTimer.singleShot(0, self._startup)

    def _startup(self):
        self._indexing(True)

        def sync():
            compact_cache(self.image_dir)
            paths = [(p, _catalog_timestamp(p)) for p in catalog_files(self.catalog_dir)]
            paths = [(p, stamp) for p, stamp in paths if stamp is not None]
            if not paths:
                return None
            path = max(paths, key=lambda item: item[1])[0]
            store = CollectionStore(self.database_path)
            try:
                store.sync_catalog(path)
            finally:
                store.close()
            return str(path)
        set_widget_text(self.status, 'Preparing local catalog…')
        self.update_button.setEnabled(False)
        self._run('startup', sync)

    def update_catalog(self, force=False):
        if self.tasks & {'startup', 'catalog'}:
            return
        set_widget_text(self.status, 'Checking Scryfall catalog…')
        self.update_button.setEnabled(False)
        self._manual_update = force

        def update():
            path, count, updated = update_catalog(force=force, output_dir=self.catalog_dir)
            self.events.indexing.emit(True)
            try:
                store = CollectionStore(self.database_path)
                try:
                    store.sync_catalog(path)
                finally:
                    store.close()
            finally:
                self.events.indexing.emit(False)
            return (str(path), count, updated, force)
        self._run('catalog', update)

    @Slot(bool)
    def _indexing(self, active):
        if not self.closing:
            self.central_widget.setEnabled(not active)
            if active:
                set_widget_text(self.status, 'Synchronizing the local catalog…')
                if self._catalog_blur_effect is None:
                    self._catalog_blur_effect = QGraphicsBlurEffect(self.central_widget)
                    self._catalog_blur_effect.setBlurRadius(13)
                    self.central_widget.setGraphicsEffect(self._catalog_blur_effect)
                if self._catalog_sync_overlay is None:
                    self._catalog_sync_overlay = CatalogSyncOverlay(self, self.language)
                self._catalog_sync_overlay.setGeometry(self.central_widget.geometry())
                self._catalog_sync_overlay.show()
                self._catalog_sync_overlay.raise_()
                self._catalog_sync_overlay.setFocus(Qt.FocusReason.OtherFocusReason)
            else:
                self.central_widget.setGraphicsEffect(None)
                self._catalog_blur_effect = None
                if self._catalog_sync_overlay is not None:
                    self._catalog_sync_overlay.hide()
                    self._catalog_sync_overlay.deleteLater()
                    self._catalog_sync_overlay = None

    @Slot(str, object, object)
    def _task_finished(self, name, result, error):
        self.tasks.discard(name)
        if self.closing:
            if not self.tasks:
                self.close()
            return
        if name == 'app_update_check':
            if error:
                if self._manual_app_update:
                    show_warning(self, 'Updates', error)
            else:
                self._offer_app_update(result)
            return
        if name == 'app_update_download':
            self.update_cancel_button.hide()
            if error:
                show_warning(self, 'Updates', error)
            elif result:
                set_widget_text(self.status, 'Update downloaded and verified.')
                self._offer_install_update(result)
            else:
                set_widget_text(self.status, 'Update download canceled.')
            return
        if name == 'connection':
            self._refresh_network_status()
            set_widget_text(self.status, f'Could not connect: {error}' if error else 'Connection to Scryfall restored.')
            return
        if name in {'scanner_estimate', 'images_estimate'}:
            if error:
                set_widget_text(self.status, f'Could not estimate the download: {error}')
                if name == 'scanner_estimate':
                    self._show_scanner()
                else:
                    show_warning(self, 'Images', error)
                return
            if name == 'scanner_estimate' and result['total'] and (not result['missing']):
                self._show_scanner()
                return
            self._show_image_choice(result, scanner=name == 'scanner_estimate')
            return
        if name == 'startup':
            self._indexing(False)
            self.update_button.setEnabled(True)
            if error:
                set_widget_text(self.status, f'Catalog preparation failed: {error}')
                show_warning(self, 'Local catalog', error)
                return
            self.refresh_inventory()
            if result:
                self.update_catalog()
            elif not self.store.get_preference('ask_missing_catalog'):
                set_widget_text(self.status, 'No catalog is available. You can download it using Update catalog.')
            elif show_question(self, 'Catalog missing', 'Download the Scryfall catalog?', QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
                self.update_catalog(force=True)
            else:
                set_widget_text(self.status, 'No catalog is available. You can download it using Update catalog.')
        elif name == 'catalog':
            self.update_button.setEnabled(True)
            if error:
                set_widget_text(self.status, f'Catalog update failed: {error}')
                if self._manual_update:
                    show_warning(self, 'Update', error)
                return
            path, count, updated, _force = result
            set_widget_text(self.status, f'Catalog updated: {count:,} printings' if updated else 'Catalog is up to date')
            if updated:
                self.catalog_model.replace([])
                self.refresh_inventory()
            self._maybe_images()
        elif name == 'images':
            self.cancel_button.hide()
            self.image_cancel = None
            if error:
                set_widget_text(self.status, f'Image download failed: {error}')
                show_warning(self, 'Images', error)
                return
            if not result['cancelled'] and (not result['failed']) and (not result.get('offline')) and (not result.get('restricted')) and self._image_signature:
                self.store.set_preference('images_complete_catalog', self._image_signature)
            set_widget_text(self.status, f'Images: {result['downloaded']:,} new, {result['skipped']:,} skipped, {result['failed']:,} errors' + (' · canceled' if result['cancelled'] else '') + (' · paused because the connection was lost' if result.get('offline') else '') + (' · stopped due to a Scryfall restriction; wait before resuming' if result.get('restricted') else ''))

    def _set_image_mode(self, mode):
        self.store.set_preference('image_download_mode', mode)
        set_widget_text(self.status, 'Image preference saved.')

    def _catalog_signature(self):
        paths = [(p, _catalog_timestamp(p)) for p in catalog_files(self.catalog_dir)]
        paths = [(p, stamp) for p, stamp in paths if stamp is not None]
        if not paths:
            return ''
        path = max(paths, key=lambda item: item[1])[0]
        stat = path.stat()
        return f'{path.name}:{stat.st_size}:{stat.st_mtime_ns}'

    def _available_image_languages(self):
        return [row[0].lower() for row in self.store.connection.execute("SELECT DISTINCT lower(lang) FROM cards WHERE lang != '' ORDER BY lower(lang)")]

    def _selected_image_languages(self):
        available = set(self._available_image_languages())
        stored = self.store.get_preference('image_download_languages', 'en')
        selected = {value.strip().lower() for value in stored.split(',') if value.strip()} & available
        if not selected and 'en' in available:
            selected = {'en'}
        return selected

    def _image_download_signature(self):
        catalog = self._catalog_signature()
        languages = ','.join(sorted(self._selected_image_languages()))
        return f'{catalog}|languages={languages}' if catalog else ''

    def _choose_image_languages(self):
        languages = self._available_image_languages()
        if not languages:
            show_information(self, 'Download languages', 'Download the card catalog first.')
            return False
        selected = self._selected_image_languages()
        dialog = QDialog(self)
        dialog.setWindowTitle('Languages to download')
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel('Select the languages whose images you want included in the bulk download.\nThe rest will download when you open those cards.'))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        choices = QWidget()
        choices_layout = QVBoxLayout(choices)
        checks = {}
        for code in languages:
            label = f'{language_name(code, self.language)} ({code.upper()})'
            check = QCheckBox(label)
            check.setChecked(code in selected)
            checks[code] = check
            choices_layout.addWidget(check)
        choices_layout.addStretch()
        scroll.setWidget(choices)
        layout.addWidget(scroll, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText('Save')
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(390, min(600, 130 + len(checks) * 31))
        translate_tree(dialog, self.language)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return False
        chosen = {code for code, check in checks.items() if check.isChecked()}
        if not chosen:
            show_information(self, 'Download languages', 'Select at least one language.')
            return False
        self.store.set_preference('image_download_languages', ','.join(sorted(chosen)))
        set_widget_text(self.status, 'Bulk download languages saved: ' + ', '.join((code.upper() for code in sorted(chosen))))
        return True

    def _selected_image_count(self):
        languages = sorted(self._selected_image_languages())
        if not languages:
            return 0
        placeholders = ','.join(('?' for _ in languages))
        row = self.store.connection.execute(f'SELECT COUNT(*) FROM cards WHERE lower(lang) IN ({placeholders})', languages).fetchone()
        return int(row[0] or 0)

    def _maybe_images(self):
        signature = self._image_download_signature()
        if not signature or self.store.get_preference('images_complete_catalog', '') == signature:
            return
        mode = self.store.get_preference('image_download_mode', 'ask')
        if mode == 'all':
            self.start_images()
        elif mode == 'ask':
            self.confirm_images()

    def confirm_images(self):
        if not self.store.card_count():
            show_information(self, 'Images', 'Download the catalog first.')
            return
        self._request_image_estimate('images_estimate')

    def _request_image_estimate(self, name):
        if self.tasks & {'scanner_estimate', 'images_estimate'}:
            return
        languages = self._selected_image_languages()
        self._run(name, lambda: estimate_images(self.database_path, self.image_dir, languages))

    def _show_image_choice(self, estimate, scanner=False):
        dialog = QMessageBox(self)
        dialog.setWindowTitle('Images and recognition' if scanner else 'Card images')
        selected_codes = ', '.join((code.upper() for code in sorted(self._selected_image_languages()))) or '—'
        explanation = f'Saved images can improve matching accuracy when the webcam cannot read the card name. Speed may vary, and heavy blur limits results. Editions with the same art may still require the set code and collector number. The visual index is prepared while the scanner is open. The bulk download includes only the selected languages: {selected_codes}. Other images download when you open those cards.'
        if not estimate['total']:
            note = 'Download the card catalog first to estimate the image download.' if not self.store.card_count() else 'The catalog has no printings in the selected languages. Choose other languages in Settings.'
            dialog.setText(explanation + '\n\n' + note)
        else:
            gb = estimate['bytes'] / 1000000000
            size = f'{gb:.2f} GB' if gb >= 0.01 else f'{estimate['bytes'] / 1000000:.1f} MB'
            dialog.setText(explanation + f'\n\nImages pending · {estimate['missing']:,} of {estimate['total']:,}\nEstimated download · {size} as thumbnails. This may take a long time. The data catalog is downloaded separately.')
            if 'images' in self.tasks:
                dialog.setInformativeText('An image download is already in progress.')
        all_button = None
        if estimate['missing'] and 'images' not in self.tasks:
            all_button = dialog.addButton('Download and open' if scanner else 'Download all', QMessageBox.ButtonRole.AcceptRole)
        demand = None
        if scanner:
            dialog.addButton('Open without downloading', QMessageBox.ButtonRole.RejectRole)
        else:
            demand = dialog.addButton('Only when viewed', QMessageBox.ButtonRole.ActionRole)
            dialog.addButton('Not now', QMessageBox.ButtonRole.RejectRole)
        languages_button = dialog.addButton('Choose languages…', QMessageBox.ButtonRole.ActionRole)
        translate_tree(dialog, self.language)
        dialog.exec()
        if all_button is not None and dialog.clickedButton() == all_button:
            self.start_images(estimate['total'])
        elif demand is not None and dialog.clickedButton() == demand:
            self._set_image_mode('on_demand')
        elif dialog.clickedButton() == languages_button and self._choose_image_languages():
            self._request_image_estimate('scanner_estimate' if scanner else 'images_estimate')
        if scanner:
            self._show_scanner()

    def start_images(self, total_hint=None):
        if 'images' in self.tasks or self.closing:
            return
        self.image_cancel = threading.Event()
        cancel = self.image_cancel
        self._image_signature = self._image_download_signature()
        languages = self._selected_image_languages()
        total = self._selected_image_count() if total_hint is None else int(total_hint)
        self.cancel_button.setEnabled(True)
        self.cancel_button.show()
        set_widget_text(self.status, 'Preparing image download…')

        def download():
            last_report = 0.0

            def report(done, total, downloaded, skipped, failed):
                nonlocal last_report
                now = time.monotonic()
                if now - last_report >= 0.25:
                    last_report = now
                    self.events.progress.emit((done, total, downloaded, skipped, failed))
            return download_all_images(self.image_dir, report, cancel, total_hint=total, languages=languages)
        self._run('images', download)

    @Slot(object)
    def _image_progress(self, values):
        done, total, downloaded, skipped, failed = values
        set_widget_text(self.status, f'Images {done:,}/{total:,} · new {downloaded:,} · errors {failed:,}')

    def cancel_images(self):
        if self.image_cancel:
            self.image_cancel.set()
            self.cancel_button.setEnabled(False)
            set_widget_text(self.status, 'Canceling download…')

    def add_selected(self):
        row = self._row(self.catalog_table.currentIndex())
        if not row or not self.finish.currentText():
            set_widget_text(self.status, 'Select a card and an available finish.')
            return
        try:
            self.store.add_card(row['card_id'], self.finish.currentText(), self.quantity.value())
        except Exception as error:
            show_warning(self, 'Could not add', str(error))
            return
        self.refresh_inventory()
        set_widget_text(self.status, 'Card added to the collection.')

    def adjust(self, change):
        row = self._row(self.inventory_table.currentIndex())
        if row:
            try:
                self.store.adjust_card(row['card_id'], row['finish'], change)
            except ValueError as error:
                show_warning(self, 'Copies reserved', str(error))
                return
            self.refresh_inventory()
            set_widget_text(self.status, 'Quantity updated.')

    def change_finish(self):
        row = self._row(self.inventory_table.currentIndex())
        if not row:
            set_widget_text(self.status, 'Select a collection row.')
            return
        new_finish = 'Foil' if row['finish'] == 'Normal' else 'Normal'
        card = self.store.get_card(row['card_id'])
        available = 'foil_available' if new_finish == 'Foil' else 'nonfoil_available'
        if not card or not card[available]:
            show_information(self, 'Finish unavailable', 'This printing does not come in that finish.')
            return
        quantity, accepted = QInputDialog.getInt(self, tr('Change finish'), tr(f'How many copies of {row['display_name'] or row['name']} will change from {row['finish']} a {new_finish}?'), 1, 1, row['quantity'])
        if not accepted:
            return
        try:
            self.store.change_finish(row['card_id'], row['finish'], new_finish, quantity)
        except Exception as error:
            show_warning(self, 'Could not change finish', str(error))
            return
        self.refresh_inventory()
        set_widget_text(self.status, f'Finish changed for {quantity} copies.')

    def remove(self):
        row = self._row(self.inventory_table.currentIndex())
        if not row:
            return
        if show_question(self, 'Delete row', f'Remove all copies of {row['name']}?', QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            try:
                self.store.remove_card(row['card_id'], row['finish'])
            except ValueError as error:
                show_warning(self, 'Copies reserved', str(error))
                return
            self.refresh_inventory()

    def clear_inventory(self):
        rows = self.store.inventory()
        if not rows:
            show_information(self, 'Collection', 'There are no collection copies to remove.')
            return
        answer = show_question(self, 'Clear the entire collection', 'All physical copies will be removed from the collection. The downloaded card catalog and images will stay untouched. Cards assigned to decks will remain as gray proxies; decks will not be deleted. Continue?', QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel)
        if answer != QMessageBox.StandardButton.Yes:
            return
        total = self.deck_store.clear_inventory()
        self.refresh_inventory()
        if self.deck_panel.current_id is None:
            self.deck_panel.refresh_overview()
        else:
            self.deck_panel.refresh_detail()
        set_widget_text(self.status, tr('Removed {count} collection copies. Deck assignments are now proxies.').format(count=total))

    def correct_inventory_printing(self):
        row = self._row(self.inventory_table.currentIndex())
        if not row:
            set_widget_text(self.status, 'Select a collection row.')
            return
        dialog = InventoryPrintingDialog(self.store, row['finish'], self)
        dialog.search.setText(row['display_name'] or row['name'])
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.card_id:
            return
        if dialog.card_id == row['card_id']:
            return
        reserved = self.store.reserved_quantity(row['card_id'], row['finish'])
        if reserved and show_question(self, 'Update card in decks', tr('{count} copies are assigned to decks. They will also be changed to the selected printing. Continue?').format(count=reserved), QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel) != QMessageBox.StandardButton.Yes:
            return
        try:
            quantity = self.store.replace_inventory_printing(row['card_id'], row['finish'], dialog.card_id)
        except ValueError as error:
            show_warning(self, 'Could not correct the printing', str(error))
            return
        self.refresh_inventory()
        if self.deck_panel.current_id is None:
            self.deck_panel.refresh_overview()
        else:
            self.deck_panel.refresh_detail()
        set_widget_text(self.status, tr('Printing corrected for {count} copies.').format(count=quantity))

    def import_dialog(self):
        dialog = ImportSourceDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        source = dialog.source_text()
        if dialog.target == 'deck':
            suggested_name = dialog.file_path.stem if dialog.file_path else 'Imported deck'
            self.deck_panel.import_deck_source(source, suggested_name)
            return
        try:
            is_json = source.lstrip().startswith('{')
            if is_json:
                added, unmatched = import_collection_text(self.store, source)
                format_name = 'archivo de la app'
            else:
                added, unmatched, format_name = import_collection(self.store, source)
        except Exception as error:
            show_warning(self, 'Import error', str(error))
            return
        self.refresh_inventory()
        set_widget_text(self.status, tr('{format} import: {count} copies added.').format(format=format_name, count=added))
        if unmatched:
            details = '\n'.join(unmatched[:12])
            if len(unmatched) > 12:
                details += f'\n… y {len(unmatched) - 12} more'
            show_warning(self, 'Partial import', tr('Added {count} copies. Lines not imported:\n{details}').format(count=added, details=details))
        else:
            show_information(self, 'Import', tr('Added {count} copies.').format(count=added))

    def export_dialog(self):
        rows = self.store.inventory()
        if not rows:
            set_widget_text(self.status, 'The collection is empty.')
            return
        plain = ''.join((f'{row['quantity']} {row['name']}\n' for row in rows))
        grouped = {}
        for row in rows:
            key = (row['name'], row['set_code'], row['collector_number'])
            grouped[key] = grouped.get(key, 0) + row['quantity']
        arena_lines = ['Deck']
        for (name, set_code, collector_number), quantity in grouped.items():
            line = f'{quantity} {name}'
            if set_code and collector_number:
                line += f' ({set_code}) {collector_number}'
            arena_lines.append(line)
        options = [{'label': 'Plain text', 'content': plain, 'filename': 'mtg_collection.txt', 'suffix': '.txt', 'file_filter': 'Text (*.txt);;All files (*)', 'description': 'Simple text format, useful for sharing a list.'}, {'label': 'MTG Arena', 'content': '\n'.join(arena_lines) + '\n', 'filename': 'mtga_collection.txt', 'suffix': '.txt', 'file_filter': 'MTG Arena text (*.txt);;All files (*)', 'description': 'MTG Arena format with a Deck header and set/collector number.'}, {'label': 'App file', 'content': export_collection_text(self.store), 'filename': 'collection.mtgcollection.json', 'suffix': '.mtgcollection.json', 'file_filter': 'MTG collection (*.mtgcollection.json);;JSON (*.json)', 'description': 'App-only format; preserves finishes, printings, and other details.'}]
        dialog = ExportPreviewDialog(self, 'Export collection', 'Copia o guarda tu Collection.', options)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            if dialog.result_action == 'save':
                set_widget_text(self.status, f'Export saved: {dialog.saved_path.name}')
            elif dialog.result_action == 'copy':
                set_widget_text(self.status, 'List copied to clipboard.')

    def closeEvent(self, event):
        if getattr(self, '_store_closed', False):
            event.accept()
            return
        if self._scanner is not None and (not self._scanner.close()):
            event.ignore()
            return
        self.preview_timer.stop()
        self.preview_cancel.set()
        self._save_ui_state()
        if self.tasks:
            self.closing = True
            if self.image_cancel:
                self.image_cancel.set()
            self.update_cancel.set()
            set_widget_text(self.status, 'Finishing tasks before closing…')
            self.update_button.setEnabled(False)
            event.ignore()
            return
        self.closing = True
        self._alignment_timer.stop()
        self.deck_panel.shutdown()
        self.thumb_loader.stop()
        self.store.close()
        self._store_closed = True
        if self._pending_update:
            app = QApplication.instance()
            if app is not None:
                app.aboutToQuit.connect(self._launch_pending_update)
        event.accept()

def main():
    app = QApplication(sys.argv)
    app.setApplicationName('MTG Card Collection Tracker')
    app.setStyle('Fusion')
    splash = StartupSplash(ICON_PATH)
    splash.show()
    app.processEvents()
    window = TrackerWindow(startup=False, startup_splash=splash)
    window.showMaximized()
    app.processEvents()
    splash.set_progress(100, tr('Ready', window.language))
    QTimer.singleShot(220, splash.close)
    QTimer.singleShot(0, window._start_after_first_run_check)
    return app.exec()
if __name__ == '__main__':
    raise SystemExit(main())
