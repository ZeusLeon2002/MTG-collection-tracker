"""Deck library, editor and import/export dialogs."""
import json
import re
import sqlite3
import threading
from pathlib import Path
from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHeaderView, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QMenu, QPushButton, QSpinBox, QStackedWidget, QToolButton, QTreeWidget, QTreeWidgetItem, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget
from card_browser import ImageGrid, ROW_ROLE
from appearance import mono_icon
from app_extras import DeckToolsDialog
from card_filters import CardFilters, matches_card
from collection_store import parse_import_details, parse_import_line
from deck_rules_api import fetch_rules
from deck_service import DeckStore, FORMATS, SECTIONS, validate_deck
from exchange_dialogs import ExportPreviewDialog, ImportSourceDialog
from i18n import set_widget_text, show_information, show_question, show_warning, translate_tree, tr
from ui_state import decode_state, encode_state

def button(text, callback, layout):
    widget = QPushButton(text)
    widget.clicked.connect(callback)
    layout.addWidget(widget)
    return widget


def empty_state(title, detail, action_label=None, callback=None):
    panel = QWidget()
    layout = QVBoxLayout(panel)
    layout.addStretch(1)
    icon = QLabel('✧')
    icon.setObjectName('emptyIcon')
    icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
    title_label = QLabel(title)
    title_label.setObjectName('emptyTitle')
    title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    detail_label = QLabel(detail)
    detail_label.setObjectName('emptyDetail')
    detail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    detail_label.setWordWrap(True)
    layout.addWidget(icon)
    layout.addWidget(title_label)
    layout.addWidget(detail_label)
    action = None
    if action_label and callback:
        action = QPushButton(action_label)
        action.setProperty('role', 'primary')
        action.clicked.connect(callback)
        layout.addWidget(action, 0, Qt.AlignmentFlag.AlignHCenter)
    layout.addStretch(1)
    return panel, title_label, detail_label, action

def parse_deck_text(source):
    """Read common Arena, MTGO, Moxfield, Archidekt and plain-text deck lists."""
    if len(source) > 25 * 1024 * 1024:
        raise ValueError('The deck file is larger than the supported 25 MB limit.')
    entries, ignored = ([], [])
    section = 'main'
    headings = {'deck': 'main', 'mainboard': 'main', 'main': 'main', 'mazo': 'main', 'principal': 'main', 'main deck': 'main', 'maindeck': 'main', 'main board': 'main', 'commander': 'commander', 'commanders': 'commander', 'comandante': 'commander', 'sideboard': 'sideboard', 'reserva': 'sideboard', 'maybeboard': None, 'companion': None}
    for original in source.splitlines():
        line = original.strip()
        if not line or line.startswith('#'):
            continue
        if line.startswith('//'):
            line = line[2:].strip()
        normalized = line.strip().strip('[]:').casefold()
        normalized = re.sub('\\s*\\(\\d+\\)\\s*$', '', normalized)
        if normalized in headings:
            section = headings[normalized] or section
            continue
        section_line = re.match('^(commander|comandante|sideboard|reserva|deck|mazo)\\s*:\\s*(.+)$', line, re.IGNORECASE)
        if section_line:
            section_name = section_line.group(1).casefold()
            section = 'commander' if section_name in {'commander', 'comandante'} else 'sideboard' if section_name in {'sideboard', 'reserva'} else 'main'
            line = section_line.group(2).strip()
        if line.casefold().startswith(('commander:', 'comandante:')):
            section = 'commander'
            line = line.split(':', 1)[1].strip()
        if line.casefold().startswith('sideboard:'):
            section = 'sideboard'
            line = line.split(':', 1)[1].strip()
        parsed = parse_import_details(line, True)
        if not parsed:
            ignored.append(original)
            continue
        quantity, name, set_code, number, finish = parsed
        entries.append({'quantity': quantity, 'section': section, 'name': name, 'set_code': set_code, 'collector_number': number, **({'finish': finish} if finish else {})})
    return (entries, ignored)

class ImportDeckSourceDialog(QDialog):
    """Import a deck either by pasting text or opening a text/JSON file."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Paste or open a deck list')
        self.resize(680, 520)
        self.suggested_name = 'Imported deck'
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('Paste a deck list or open a text file. Quantities, sections, and printings will be detected.'))
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText('Commander\n1x Card name (SET) 123\n\nDeck\n4 Card name')
        layout.addWidget(self.text, 1)
        row = QHBoxLayout()
        open_button = QPushButton('Open file…')
        open_button.clicked.connect(self.open_file)
        row.addWidget(open_button)
        row.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText('Continue')
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        row.addWidget(buttons)
        layout.addLayout(row)
        translate_tree(self)

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(self, tr('Open deck'), '', tr('Decks (*.txt *.json);;All (*)'))
        if not path:
            return
        try:
            source_path = Path(path)
            if source_path.stat().st_size > 25 * 1024 * 1024:
                raise ValueError('The deck file is larger than the supported 25 MB limit.')
            self.text.setPlainText(source_path.read_text(encoding='utf-8-sig'))
            self.suggested_name = source_path.stem
        except (OSError, UnicodeError) as error:
            show_warning(self, 'Could not open file', str(error))

class ImportPrintingDialog(QDialog):
    """Let users map deck lines to the compatible physical printings they own."""

    def __init__(self, entries, choices, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Choose printings from your collection')
        self.resize(820, 520)
        self.rows = list(choices.items())
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('Choose which available printing to use for each card. Copies reserved in other decks are not listed.'))
        self.table = QTableWidget(len(self.rows), 3)
        self.table.setHorizontalHeaderLabels(['Card from list', 'Copies', 'Printing in your collection'])
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        for row_index, (entry_index, options) in enumerate(self.rows):
            entry = entries[entry_index]
            name = str(entry.get('name') or options[0].get('display_name') or options[0]['name'])
            if entry.get('set_code'):
                name += f' · archivo {entry['set_code']}'
            self.table.setItem(row_index, 0, QTableWidgetItem(name))
            self.table.setItem(row_index, 1, QTableWidgetItem(f'×{entry['quantity']}'))
            combo = QComboBox()
            for option in options:
                language = (option.get('lang') or '—').upper()
                label = f'{option['set_code']} #{option['collector_number']} · {language} · {option['finish']} · ' + tr('{count} available').format(count=option['free'])
                combo.addItem(label, (option['card_id'], option['finish']))
            self.table.setCellWidget(row_index, 2, combo)
        layout.addWidget(self.table, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText('Use these printings')
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        translate_tree(self)

    def selections(self):
        result = {}
        for row_index, (entry_index, _options) in enumerate(self.rows):
            combo = self.table.cellWidget(row_index, 2)
            if combo is not None:
                result[entry_index] = combo.currentData()
        return result

class DeckDetailsDialog(QDialog):

    def __init__(self, parent, name='', format_key='commander', notes=''):
        super().__init__(parent)
        self.setWindowTitle('Deck details')
        form = QFormLayout(self)
        self.name = QLineEdit(name)
        self.format = QComboBox()
        for key, fmt in FORMATS.items():
            self.format.addItem(fmt.label, key)
        self.format.setCurrentIndex(max(0, self.format.findData(format_key)))
        self.notes = QPlainTextEdit(notes)
        self.notes.setMaximumHeight(100)
        form.addRow('Name', self.name)
        form.addRow('Format', self.format)
        form.addRow('Notes', self.notes)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        translate_tree(self)

    def values(self):
        return (self.name.text(), self.format.currentData(), self.notes.toPlainText())

class AddDeckCardsDialog(QDialog):

    def __init__(self, parent, decks):
        super().__init__(parent)
        self.decks = decks
        self.selected = None
        self._closed = False
        self.catalog_mode = False
        self.setWindowTitle('Add cards to deck')
        self.resize(780, 500)
        layout = QVBoxLayout(self)
        search = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText('Search card, set, or number…')
        self.query.returnPressed.connect(self.search)
        search.addWidget(self.query)
        self.catalog_button = QPushButton('Search catalog')
        self.catalog_button.setCheckable(True)
        self.catalog_button.toggled.connect(self._mode)
        search.addWidget(self.catalog_button)
        layout.addLayout(search)
        self.results = QTreeWidget()
        self.results.setHeaderLabels(['Card', 'Set', 'No.', 'Language', 'Available', 'In decks'])
        self.results.currentItemChanged.connect(self._select)
        layout.addWidget(self.results)
        form = QHBoxLayout()
        self.section = QComboBox()
        for key, label in SECTIONS.items():
            self.section.addItem(label, key)
        self.finish = QComboBox()
        self.finish.addItems(['Normal', 'Foil'])
        self.finish.currentTextChanged.connect(self._availability)
        self.qty = QSpinBox()
        self.qty.setRange(1, 9999)
        for w in (self.section, self.finish, self.qty):
            form.addWidget(w)
        layout.addLayout(form)
        self.info = QLabel('Select a printing.')
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText('Add')
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(200)
        self.search_timer.timeout.connect(self.search)
        self.query.textChanged.connect(lambda: self.search_timer.start())
        self._restore_preferences()
        self.search()
        translate_tree(self)

    def _restore_preferences(self):
        store = self.decks.store
        try:
            geometry = store.get_preference('deck_search_geometry', '')
            header = store.get_preference('deck_search_header', '')
            if geometry:
                self.restoreGeometry(decode_state(geometry))
            if header:
                self.results.header().restoreState(decode_state(header))
            self.query.setText(store.get_preference('deck_search_query', ''))
        except (ValueError, TypeError, UnicodeError):
            pass

    def done(self, result):
        self._closed = True
        self.search_timer.stop()
        store = self.decks.store
        store.set_preference('deck_search_geometry', encode_state(self.saveGeometry()))
        store.set_preference('deck_search_header', encode_state(self.results.header().saveState()))
        store.set_preference('deck_search_query', self.query.text())
        super().done(result)

    def closeEvent(self, event):
        self._closed = True
        self.search_timer.stop()
        super().closeEvent(event)

    def _mode(self, catalog):
        self.catalog_mode = catalog
        set_widget_text(self.catalog_button, 'View collection' if catalog else 'Search catalog')
        self.search()

    def search(self):
        if self._closed:
            return
        self.search_timer.stop()
        self.results.clear()
        usage = self.decks.usage()

        def free_for(card, finish):
            return self.decks.available(card['card_id'], finish)
        query = self.query.text().strip().casefold()
        if self.catalog_mode:
            cards = self.decks.store.search_cards(self.query.text(), limit=200)
        else:
            cards = [r for r in self.decks.store.inventory() if not query or any((query in str(r[k]).casefold() for k in ('name', 'set_code', 'set_name', 'collector_number')))]
            cards.sort(key=lambda r: (-free_for(r, r['finish']), r['name']))
            cards = cards[:300]
        for card in cards:
            used = [f'{name} ({qty}{(' proxy' if proxy else '')})' for finish in ('Normal', 'Foil') for name, qty, proxy in usage.get((card['card_id'], finish), [])]
            finishes = (card['finish'],) if 'finish' in card.keys() else ('Normal', 'Foil')
            free = sum((free_for(card, f) for f in finishes))
            label = (card['display_name'] or card['name']) + (f' · {card['finish']}' if 'finish' in card.keys() else '')
            item = QTreeWidgetItem([label, card['set_code'], card['collector_number'], (card['lang'] or '—').upper(), str(free), ', '.join(used)])
            item.setData(0, ROW_ROLE, dict(card))
            self.results.addTopLevelItem(item)
        first = self.results.topLevelItem(0)
        if first:
            self.results.setCurrentItem(first)
        translate_tree(self)

    def _select(self, current, _previous):
        self.selected = current.data(0, ROW_ROLE) if current else None
        if self.selected and self.selected.get('finish'):
            self.finish.setCurrentText(self.selected['finish'])
        self._availability()

    def _availability(self, *_args):
        if not self.selected:
            return
        finish = self.finish.currentText()
        free = self.decks.available(self.selected['card_id'], finish)
        places = self.decks.placements(self.selected['card_id'], finish)
        used = ', '.join((f'{p['deck_name']} ×{p['quantity']}' for p in places))
        set_widget_text(self.info, tr('Available copies: {count}.').format(count=free) + (tr(' Reserved in {decks}.').format(decks=used) if used else ''))

    def _accept(self):
        if self.selected:
            self.accept()
        else:
            set_widget_text(self.info, 'Select a printing.')

class DeckAssemblySession(QObject):
    """Temporary checklist for physically gathering a deck; never edits inventory."""
    changed = Signal()

    def __init__(self, deck_store, deck_id, parent=None):
        super().__init__(parent)
        self.deck_store = deck_store
        self.deck_id = deck_id
        self.rows = [dict(row) for row in deck_store.cards(deck_id)]
        self.found = [0] * len(self.rows)
        self.events = []
        self.copy_details = {}
        self.used_copies = set()
        for index, requirement in enumerate(self.rows):
            if requirement['proxy']:
                continue
            copies = deck_store.db.execute('''SELECT i.copy_id, i.condition, i.location, i.date_added, i.notes
                FROM deck_copy_assignments a JOIN inventory_copies i ON i.copy_id=a.copy_id
                WHERE a.deck_id=? AND i.card_id=? AND i.finish=? AND a.section=? ORDER BY i.copy_id''',
                (deck_id, requirement['card_id'], requirement['finish'], requirement['section'])).fetchall()
            self.copy_details[index] = [dict(copy) for copy in copies]

    def options_for(self, candidate):
        options = []
        for index, requirement in enumerate(self.rows):
            if self.found[index] >= requirement['quantity']:
                continue
            if requirement['finish'] == 'Foil' and not candidate.get('foil_available'):
                continue
            if requirement['finish'] == 'Normal' and not candidate.get('nonfoil_available'):
                continue
            exact_printing = candidate['card_id'] == requirement['card_id']
            if requirement['proxy']:
                compatible = exact_printing or bool(candidate.get('oracle_id') and candidate.get('oracle_id') == requirement.get('oracle_id'))
            else:
                compatible = exact_printing
            if compatible:
                if requirement['proxy']:
                    options.append((index, None))
                else:
                    copies = self.copy_details.get(index, [])
                    available = [copy for copy in copies if copy['copy_id'] not in self.used_copies]
                    options.extend((index, copy['copy_id']) for copy in available)
                    if not copies:
                        options.append((index, None))
        return options

    def record(self, candidate, option):
        if option not in self.options_for(candidate):
            return False
        requirement_index, copy_id = option
        self.found[requirement_index] += 1
        if copy_id is not None:
            self.used_copies.add(copy_id)
        self.events.append((requirement_index, copy_id))
        self.changed.emit()
        return True

    def undo_last(self):
        if not self.events:
            return False
        index, copy_id = self.events.pop()
        self.found[index] = max(0, self.found[index] - 1)
        if copy_id is not None:
            self.used_copies.discard(copy_id)
        self.changed.emit()
        return True

    def complete(self):
        return all(self.found[i] >= row['quantity'] for i, row in enumerate(self.rows))


class DeckAssemblyDialog(QDialog):
    def __init__(self, deck_store, deck_id, parent=None):
        super().__init__(parent)
        self.deck_store = deck_store
        self.deck_id = deck_id
        self.session = DeckAssemblySession(deck_store, deck_id, self)
        self.setWindowTitle('Assemble deck')
        self.resize(780, 560)
        layout = QVBoxLayout(self)
        intro = QLabel('Scan cards as you find them. Physical cards must match the deck printing and finish; proxy slots accept a compatible printing with the same card identity. This checklist does not modify your inventory or deck.')
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.table = QTreeWidget()
        self.table.setHeaderLabels(['Card', 'Required printing', 'Finish', 'Type', 'Found'])
        self.table.header().setStretchLastSection(True)
        layout.addWidget(self.table, 1)
        self.progress = QLabel()
        layout.addWidget(self.progress)
        actions = QHBoxLayout()
        scan = QPushButton('Scan cards…')
        scan.setProperty('role', 'primary')
        scan.clicked.connect(self.open_scanner)
        actions.addWidget(scan)
        undo = QPushButton('Undo last match')
        undo.clicked.connect(self.session.undo_last)
        actions.addWidget(undo)
        actions.addStretch()
        close = QPushButton('Close')
        close.clicked.connect(self.accept)
        actions.addWidget(close)
        layout.addLayout(actions)
        self.session.changed.connect(self.refresh)
        self.refresh()
        translate_tree(self)

    def refresh(self):
        self.table.clear()
        for index, row in enumerate(self.session.rows):
            name = row.get('display_name') or row.get('name') or 'Card'
            printing = f"{row.get('set_code', '').upper()} {row.get('collector_number', '')} · {(row.get('lang') or '—').upper()}"
            kind = 'Proxy' if row['proxy'] else 'Physical'
            item = QTreeWidgetItem([name, printing, row['finish'], kind, f"{self.session.found[index]} / {row['quantity']}"])
            item.setData(0, Qt.ItemDataRole.UserRole, index)
            self.table.addTopLevelItem(item)
        total = sum(row['quantity'] for row in self.session.rows)
        found = sum(self.session.found)
        set_widget_text(self.progress, tr('Found {found} of {total} cards.').format(found=found, total=total) + (tr(' Deck is ready.') if self.session.complete() else ''))

    def open_scanner(self):
        window = self.parentWidget()
        while window and not (hasattr(window, 'database_path') and hasattr(window, 'image_dir')):
            window = window.parentWidget()
        if not window:
            show_warning(self, 'Scanner unavailable', 'Could not access the application image and catalog paths.')
            return
        from scanner_ui import ScannerDialog
        scanner = ScannerDialog(window.store, window.database_path, window.image_dir, self, assembly_session=self.session)
        scanner.exec()
        self.refresh()


class DeckPanel(QWidget):
    changed = Signal()
    preview = Signal(object)
    rules_done = Signal(object, object)

    def __init__(self, store, loader, parent=None):
        super().__init__(parent)
        self.decks = DeckStore(store)
        self.loader = loader
        self.theme = 'dark'
        self.current_id = None
        self.current_row = None
        self.overview_grid_mode = False
        self.detail_grid_mode = False
        self.cancel = threading.Event()
        self.fetching = False
        self.attempted = set()
        self.rules_done.connect(self._rules_done, Qt.ConnectionType.QueuedConnection)
        layout = QVBoxLayout(self)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack)
        overview = QWidget()
        box = QVBoxLayout(overview)
        bar = QHBoxLayout()
        new_deck_button = button('New deck', self.new_deck, bar)
        new_deck_button.setProperty('role', 'primary')
        button('Import deck…', self.import_deck, bar)
        bar.addStretch()
        self.overview_toggle = QToolButton()
        self.overview_toggle.setIconSize(QSize(20, 20))
        self.overview_toggle.clicked.connect(lambda: self._overview_mode(not self.overview_grid_mode))
        bar.addWidget(self.overview_toggle)
        box.addLayout(bar)
        self.deck_query = QLineEdit()
        self.deck_query.setPlaceholderText('Filter decks by name or format…')
        self.deck_query.textChanged.connect(self.refresh_overview)
        box.addWidget(self.deck_query)
        self.overview_stack = QStackedWidget()
        self.deck_list = QTreeWidget()
        self.deck_list.setHeaderLabels(['Deck', 'Format', 'Cards', 'Proxies', 'Value (USD)', 'Status'])
        self.deck_list.header().setStretchLastSection(True)
        self.deck_list.itemClicked.connect(lambda item, _col: self.open_deck(item.data(0, ROW_ROLE)['id']))
        self.deck_grid = ImageGrid(loader)
        self.deck_grid.itemClicked.connect(lambda item: self.open_deck(item.data(ROW_ROLE)['id']))
        self.deck_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.deck_list.customContextMenuRequested.connect(self._overview_menu)
        self.deck_grid.context_row.connect(self._overview_grid_menu)
        self.overview_stack.addWidget(self.deck_list)
        self.overview_stack.addWidget(self.deck_grid)
        self.overview_empty, self.overview_empty_title, self.overview_empty_detail, self.create_first_deck = empty_state(
            'Your deck library is empty', 'Build your first deck or import a list you already have.',
            'Create your first deck', self.new_deck,
        )
        self.overview_stack.addWidget(self.overview_empty)
        box.addWidget(self.overview_stack)
        self.stack.addWidget(overview)
        detail = QWidget()
        box = QVBoxLayout(detail)
        bar = QHBoxLayout()
        button('← Decks', self.back, bar)
        self.title = QLabel()
        self.title.setObjectName('viewTitle')
        bar.addWidget(self.title, 1)
        self._menu_button('More ▾', (('Edit deck', self.edit_deck), ('Delete deck', self.delete_deck), ('Refresh rules', lambda: self.fetch(force=True))), bar)
        box.addLayout(bar)
        self.info = QLabel()
        self.info.setObjectName('summary')
        self.info.setWordWrap(True)
        box.addWidget(self.info)
        self.deck_state = QLabel()
        box.addWidget(self.deck_state)
        actions = QHBoxLayout()
        add_cards_button = button('Add cards', self.add_cards, actions)
        add_cards_button.setProperty('role', 'primary')
        button('Export…', self.export_deck, actions)
        button('Assemble deck…', self.assemble_deck, actions)
        button('Deck tools…', self.deck_tools, actions)
        self.active_button = button('Deactivate deck', self.toggle_active, actions)
        self._menu_button('Card actions ▾', (('Set as commander', self.make_commander), ('Move section', self.move_card), ('Remove', self.remove_card)), actions)
        box.addLayout(actions)
        self.card_filters = CardFilters('Filter deck cards…')
        self.card_filters.changed.connect(self.refresh_detail)
        box.addWidget(self.card_filters)
        modes = QHBoxLayout()
        modes.addStretch()
        self.detail_toggle = QToolButton()
        self.detail_toggle.setIconSize(QSize(20, 20))
        self.detail_toggle.clicked.connect(lambda: self._detail_mode(not self.detail_grid_mode))
        modes.addWidget(self.detail_toggle)
        box.addLayout(modes)
        self.detail_stack = QStackedWidget()
        self.card_list = QTreeWidget()
        self.card_list.setHeaderLabels(['Card', 'Section', 'Finish', 'Copies', 'Status'])
        self.card_list.header().setStretchLastSection(True)
        self.card_list.currentItemChanged.connect(self._list_selected)
        self.card_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.card_list.customContextMenuRequested.connect(self._card_list_menu)
        self.card_grid = ImageGrid(loader)
        self.card_grid.selected.connect(self._select_card)
        self.card_grid.context_row.connect(self._card_menu)
        self.detail_stack.addWidget(self.card_list)
        self.detail_stack.addWidget(self.card_grid)
        self.detail_empty, self.detail_empty_title, self.detail_empty_detail, _ = empty_state(
            'No cards to show', 'Add cards to this deck or adjust the filters.'
        )
        self.detail_stack.addWidget(self.detail_empty)
        box.addWidget(self.detail_stack, 1)
        self.analysis = QPlainTextEdit()
        self.analysis.setReadOnly(True)
        self.analysis.setMaximumHeight(150)
        box.addWidget(self.analysis)
        self.stack.addWidget(detail)
        self.refresh_overview()
        translate_tree(self)

    def assemble_deck(self):
        if not self.current_id:
            return
        dialog = DeckAssemblyDialog(self.decks, self.current_id, self.window())
        dialog.exec()

    def shutdown(self):
        self.cancel.set()

    @staticmethod
    def _menu_button(label, entries, layout):
        widget = QToolButton()
        widget.setText(label)
        widget.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(widget)
        for text, callback in entries:
            menu.addAction(text, callback)
        widget.setMenu(menu)
        layout.addWidget(widget)

    def _overview_menu(self, point):
        item = self.deck_list.itemAt(point)
        if item:
            self._overview_grid_menu(item.data(0, ROW_ROLE), self.deck_list.viewport().mapToGlobal(point))

    def _overview_grid_menu(self, row, point):
        if not row:
            return
        menu = QMenu(self)
        menu.addAction('Open deck', lambda: self.open_deck(row['id']))
        menu.addAction('Edit deck', lambda: (self.open_deck(row['id']), self.edit_deck()))
        menu.addAction('Export deck', lambda: (self.open_deck(row['id']), self.export_deck()))
        menu.addAction('Deactivate deck' if row['active'] else 'Activate deck', lambda: (self.open_deck(row['id']), self.toggle_active()))
        translate_tree(menu)
        menu.exec(point)

    def _card_list_menu(self, point):
        item = self.card_list.itemAt(point)
        if item:
            self._select_card(item.data(0, ROW_ROLE))
            self._card_menu(self.current_row, self.card_list.viewport().mapToGlobal(point))

    def _card_menu(self, row, point):
        if not row:
            return
        self._select_card(row)
        menu = QMenu(self)
        menu.addAction('Set as commander', self.make_commander)
        menu.addAction('Replace with a compatible collection printing…', self.replace_with_inventory)
        menu.addAction('Move section…', self.move_card)
        menu.addAction('Remove from deck…', self.remove_card)
        translate_tree(menu)
        menu.exec(point)

    def _overview_mode(self, grid):
        self.overview_grid_mode = bool(grid)
        self.overview_toggle.setIcon(mono_icon('list' if grid else 'grid', self.theme))
        target = 'list' if grid else 'grid'
        self.overview_toggle.setToolTip(tr(f'Switch to {target}'))
        self.overview_toggle.setAccessibleName(tr(f'Switch to {target}'))
        self.refresh_overview()

    def _detail_mode(self, grid):
        self.detail_grid_mode = bool(grid)
        self.detail_toggle.setIcon(mono_icon('list' if grid else 'grid', self.theme))
        target = 'list' if grid else 'grid'
        self.detail_toggle.setToolTip(tr(f'Switch to {target}'))
        self.detail_toggle.setAccessibleName(tr(f'Switch to {target}'))
        self.refresh_detail()

    def set_theme(self, mode):
        self.theme = mode
        self._overview_mode(self.overview_grid_mode)
        self._detail_mode(self.detail_grid_mode)
        self.card_filters.set_theme(mode)

    def refresh_overview(self):
        self.deck_list.clear()
        rows = []
        for deck in self.decks.decks():
            query = self.deck_query.text().strip().casefold()
            format_label = tr(FORMATS[deck['format']].label)
            if query and query not in (deck['name'] + ' ' + format_label).casefold():
                continue
            cards = self.decks.cards(deck['id'])
            count = sum((r['quantity'] for r in cards if r['section'] != 'sideboard'))
            proxies = sum((r['quantity'] for r in cards if r['proxy']))
            value = self.decks.total_value(deck['id'])
            status = tr('Active') if deck['active'] else tr('Disabled')
            item = QTreeWidgetItem([deck['name'], format_label, str(count), str(proxies), f'${value:,.2f}' if value is not None else '—', status])
            item.setData(0, ROW_ROLE, dict(deck))
            from PySide6.QtGui import QColor
            if not deck['active']:
                for column in range(6):
                    item.setForeground(column, QColor('#929292'))
            item.setForeground(5, QColor('#54b879') if deck['active'] else QColor('#e06b6b'))
            self.deck_list.addTopLevelItem(item)
            cover = next((r for r in cards if r['section'] == 'commander'), cards[0] if cards else None)
            state = tr('Active') if deck['active'] else tr('Disabled')
            rows.append({'id': deck['id'], 'name': deck['name'], 'card_id': cover['card_id'] if cover else None,
                         'inactive': not bool(deck['active']), 'status': state,
                         'status_color': '#54b879' if deck['active'] else '#e06b6b',
                         'subtitle': f'{format_label} · ' + (f'${value:,.2f}' if value is not None else tr('Value unavailable'))})
        self.deck_grid.set_rows(rows)
        self.overview_stack.setCurrentIndex(2 if not rows else 1 if self.overview_grid_mode else 0)
        translate_tree(self)

    def new_deck(self):
        dialog = DeckDetailsDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                self.open_deck(self.decks.save_deck(*dialog.values()))
                self.changed.emit()
            except ValueError as error:
                show_warning(self, 'Deck', str(error))

    def open_deck(self, deck_id):
        self.current_id = deck_id
        self.current_row = None
        self.preview.emit(None)
        self.stack.setCurrentIndex(1)
        self.refresh_detail()
        self.fetch()

    def back(self):
        self.current_id = None
        self.current_row = None
        self.stack.setCurrentIndex(0)
        self.refresh_overview()
        self.preview.emit(None)

    def refresh_detail(self):
        deck = self.decks.deck(self.current_id)
        if not deck:
            return
        if self.current_row is not None:
            self.current_row = None
            self.preview.emit(None)
        cards = [dict(r) for r in self.decks.cards(self.current_id)]
        set_widget_text(self.title, f'{deck['name']} · {tr(FORMATS[deck['format']].label)}')
        set_widget_text(self.deck_state, 'Active' if deck['active'] else 'Disabled')
        self.deck_state.setStyleSheet('color: #54b879; font-weight: 600;' if deck['active'] else 'color: #e06b6b; font-weight: 600;')
        set_widget_text(self.active_button, 'Deactivate deck' if deck['active'] else 'Activate deck')
        counts = {section: sum((r['quantity'] for r in cards if r['section'] == section)) for section in SECTIONS}
        value = self.decks.total_value(self.current_id)
        summary = f'{tr('Main')} {counts['main']} · {tr('Commander')} {counts['commander']} · {tr('Sideboard')} {counts['sideboard']}'
        summary += f' · {tr('Value')} ${value:,.2f}' if value is not None else f' · {tr('Value unavailable')}'
        set_widget_text(self.info, summary + (f'\n{deck['notes']}' if deck['notes'] else ''))
        self.card_list.clear()
        visible = [r for r in cards if matches_card(dict(r, in_deck=True), self.card_filters.values())]
        for row in visible:
            item = QTreeWidgetItem([row.get('display_name') or row['name'], tr(SECTIONS[row['section']]), row['finish'], str(row['quantity']), 'Proxy' if row['proxy'] else 'Owned'])
            item.setData(0, ROW_ROLE, row)
            if row['proxy'] or not deck['active']:
                from PySide6.QtGui import QColor
                for column in range(5):
                    item.setForeground(column, QColor('#999999'))
            self.card_list.addTopLevelItem(item)
        self.card_grid.set_rows([dict(r, inactive=not bool(deck['active'])) for r in visible])
        self.detail_stack.setCurrentIndex(2 if not visible else 1 if self.detail_grid_mode else 0)
        if not visible:
            if cards:
                set_widget_text(self.detail_empty_title, 'No cards match these filters')
                set_widget_text(self.detail_empty_detail, 'Clear a filter or try a different search.')
            else:
                set_widget_text(self.detail_empty_title, 'This deck has no cards yet')
                set_widget_text(self.detail_empty_detail, 'Add cards from your collection or search the catalog.')
        errors, warnings = validate_deck(deck['format'], cards)
        self.analysis.setPlainText('\n'.join([tr('Validation')] + [f'✗ {tr(e)}' for e in errors] + [f'⚠ {tr(w)}' for w in warnings] + ([tr('No issues detected')] if not errors and (not warnings) else [])))
        translate_tree(self)

    def _list_selected(self, current, _previous):
        if current:
            self._select_card(current.data(0, ROW_ROLE))

    def _select_card(self, row):
        if row:
            self.current_row = row
            self.preview.emit(row)

    def edit_deck(self):
        deck = self.decks.deck(self.current_id)
        if not deck:
            return
        dialog = DeckDetailsDialog(self, deck['name'], deck['format'], deck['notes'])
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                self.decks.save_deck(*dialog.values(), deck_id=self.current_id)
                self.refresh_detail()
                self.changed.emit()
            except ValueError as error:
                show_warning(self, 'Deck', str(error))

    def delete_deck(self):
        if show_question(self, 'Delete deck', 'Delete the deck and release its copies?', QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self.decks.delete_deck(self.current_id)
            self.back()
            self.changed.emit()

    def toggle_active(self):
        deck = self.decks.deck(self.current_id)
        if not deck:
            return
        if deck['active']:
            if show_question(self, 'Deactivate deck', 'This releases its physical cards so active decks can use them. The deck list will be kept.', QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel) != QMessageBox.StandardButton.Yes:
                return
            self.decks.set_active(self.current_id, False)
        else:
            conflicts = self.decks.activation_conflicts(self.current_id)
            if conflicts['shortages']:
                details = '\n'.join(f"• {row['name']} · {row['finish']}: {row['owned']} / {row['required']} owned" for row in conflicts['shortages'])
                show_warning(self, 'Cannot activate deck', tr('The collection does not contain enough physical copies for this deck:') + '\n' + details)
                return
            blockers = conflicts['blockers']
            if blockers:
                names = '\n'.join(f'• {name}' for name in blockers.values())
                prompt = tr('These active decks use printings required by this deck:') + '\n' + names + '\n\n' + tr('To activate this deck, all listed decks will be deactivated. Continue?')
                if show_question(self, 'Activate deck', prompt, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel) != QMessageBox.StandardButton.Yes:
                    return
            try:
                self.decks.set_active(self.current_id, True, deactivate_conflicts=True)
            except ValueError as error:
                show_warning(self, 'Cannot activate deck', str(error))
                return
        self.refresh_overview()
        self.refresh_detail()
        self.changed.emit()

    def add_cards(self):
        dialog = AddDeckCardsDialog(self, self.decks)
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.selected:
            return
        self.assign_card(self.current_id, dialog.selected['card_id'], dialog.finish.currentText(), dialog.section.currentData(), dialog.qty.value())

    def add_from_card(self, card):
        decks = self.decks.decks()
        if not decks:
            show_information(self.window(), 'Decks', 'Create a deck in the Decks tab to add this card.')
            return
        labels = [f'{d['name']} · {tr(FORMATS[d['format']].label)} #{d['id']}' for d in decks]
        label, ok = QInputDialog.getItem(self.window(), tr('Add to deck'), tr('Destination deck'), labels, 0, False)
        if not ok:
            return
        target = decks[labels.index(label)]['id']
        finish = card.get('finish')
        if not finish:
            finishes = [f for f, key in (('Normal', 'nonfoil_available'), ('Foil', 'foil_available')) if card.get(key)]
            if not finishes:
                return
            finish, ok = QInputDialog.getItem(self.window(), tr('Finish'), tr('Finish'), finishes, 0, False)
            if not ok:
                return
        section_keys = list(SECTIONS)
        labels = [tr(SECTIONS[key]) for key in section_keys]
        label, ok = QInputDialog.getItem(self.window(), tr('Section'), tr('Deck section'), labels, 0, False)
        if ok:
            self.assign_card(target, card['card_id'], finish, section_keys[labels.index(label)], 1)

    def assign_card(self, target, card_id, finish, section, qty):
        free = min(qty, self.decks.available(card_id, finish))
        left = qty - free
        transfers = []
        examples = 0
        if left:
            places = [dict(p) for p in self.decks.placements(card_id, finish, target)]
            keep_physical = self.decks.can_keep_physical(target, card_id, finish, qty)
            box = QMessageBox(self.window())
            box.setWindowTitle('Not enough copies')
            box.setText(tr('{count} unassigned copies are missing with the {finish} finish.').format(count=left, finish=tr(finish)))
            move = box.addButton('Move from another deck', QMessageBox.ButtonRole.ActionRole) if places else None
            example = box.addButton('Add proxies', QMessageBox.ButtonRole.AcceptRole)
            keep = box.addButton('Keep physical cards and deactivate this deck', QMessageBox.ButtonRole.ActionRole) if keep_physical else None
            box.addButton(QMessageBox.StandardButton.Cancel)
            translate_tree(box)
            box.exec()
            if keep is not None and box.clickedButton() == keep:
                try:
                    self.decks.keep_physical_and_deactivate(target, card_id, finish, section, qty)
                except ValueError as error:
                    show_warning(self, 'Add', str(error))
                    return
                self.refresh_overview()
                self.refresh_detail()
                self.changed.emit()
                return
            elif box.clickedButton() == example:
                examples = left
            elif move is not None and box.clickedButton() == move:
                while left and places:
                    labels = [f'{p['deck_name']} · {tr(SECTIONS[p['section']])} ×{p['quantity']}' for p in places]
                    label, ok = QInputDialog.getItem(self.window(), tr('Source'), tr('Source deck'), labels, 0, False)
                    if not ok:
                        return
                    place = places.pop(labels.index(label))
                    amount, ok = QInputDialog.getInt(self.window(), tr('Move copies'), tr('Copies to move'), min(left, place['quantity']), 1, min(left, place['quantity']))
                    if not ok:
                        return
                    transfers.append((self.decks.key(place), amount))
                    left -= amount
                if left:
                    if show_question(self.window(), 'Copies restantes', tr('Add {count} proxies for the remaining copies?').format(count=left), QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel) != QMessageBox.StandardButton.Yes:
                        return
                    examples = left
                if show_question(self.window(), 'Confirm move', 'The selected copies will be removed from their source decks. Continue?', QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel) != QMessageBox.StandardButton.Yes:
                    return
            else:
                return
        try:
            if free:
                self.decks.add(target, card_id, finish, section, free)
            for key, amount in transfers:
                self.decks.transfer(key, target, section, amount)
            if examples:
                self.decks.add(target, card_id, finish, section, examples, proxy=True)
        except ValueError as error:
            show_warning(self, 'Add', str(error))
        self.refresh_detail()
        self.fetch()
        self.changed.emit()

    def make_commander(self):
        if not self.current_row:
            return
        if self.current_row['section'] != 'commander':
            self.decks.move(self.current_row, 'commander', 1)
            self.current_row = None
            self.refresh_detail()
            self.changed.emit()

    def replace_with_inventory(self):
        row = self.current_row
        if not row:
            return
        options = self.decks.compatible_inventory([{'name': row['name'], 'oracle_id': row.get('oracle_id'), 'quantity': row['quantity']}]).get(0, [])
        if not row['proxy']:
            options = [option for option in options if (option['card_id'], option['finish']) != (row['card_id'], row['finish'])]
        if not options:
            show_information(self, 'Compatible printing', 'There are no compatible unassigned copies in the collection.')
            return
        labels = [f'{option['display_name']} · {option['set_code']} #{option['collector_number']} · {option['finish']} · ' + tr('{count} available').format(count=option['free']) for option in options]
        label, accepted = QInputDialog.getItem(self, tr('Compatible printing'), tr('Compatible printing'), labels, 0, False)
        if not accepted:
            return
        option = options[labels.index(label)]
        maximum = min(row['quantity'], option['free'])
        quantity, accepted = QInputDialog.getInt(self, tr('Copies to replace'), tr('Copies to replace'), maximum, 1, maximum)
        if not accepted:
            return
        try:
            self.decks.replace_card(self.current_id, row, option['card_id'], option['finish'], quantity)
        except ValueError as error:
            show_warning(self, 'Could not replace the printing', str(error))
            return
        self.current_row = None
        self.refresh_detail()
        self.fetch()
        self.changed.emit()

    def remove_card(self):
        if not self.current_row:
            return
        qty, ok = QInputDialog.getInt(self, tr('Remove'), tr('Copies to remove'), 1, 1, self.current_row['quantity'])
        if ok:
            self.decks.remove(self.decks.key(self.current_row), qty)
            self.current_row = None
            self.refresh_detail()
            self.changed.emit()

    def move_card(self):
        if not self.current_row:
            return
        section_keys = list(SECTIONS)
        labels = [tr(SECTIONS[key]) for key in section_keys]
        label, ok = QInputDialog.getItem(self, tr('Move'), tr('Destination section'), labels, 0, False)
        if ok:
            self.decks.move(self.current_row, section_keys[labels.index(label)])
            self.current_row = None
            self.refresh_detail()
            self.changed.emit()

    def fetch(self, force=False):
        if self.fetching or self.current_id is None or self.cancel.is_set():
            return
        ids = self.decks.missing_rules(self.current_id, max_age=0 if force else 86400)
        if not force:
            ids = [card_id for card_id in ids if card_id not in self.attempted]
        if not ids:
            return
        self.attempted.update(ids)
        self.fetching = True

        def worker():
            try:
                cards, error = (fetch_rules(ids, self.cancel), None)
            except Exception as exc:
                cards, error = ([], str(exc))
            if not self.cancel.is_set():
                try:
                    self.rules_done.emit(cards, error)
                except RuntimeError:
                    pass
        threading.Thread(target=worker, daemon=True).start()

    @Slot(object, object)
    def _rules_done(self, cards, error):
        self.fetching = False
        if self.cancel.is_set():
            return
        self.decks.save_rules(cards)
        if self.current_id is not None:
            self.refresh_detail()
        if error:
            self.analysis.appendPlainText(f'Could not update rules: {error}')
        else:
            self.fetch()

    def export_deck(self):
        deck = self.decks.deck(self.current_id)
        if not deck:
            return
        cards = [dict(row) for row in self.decks.cards(self.current_id)]
        lines = []
        for section, title in (('commander', 'Commander'), ('main', 'Deck'), ('sideboard', 'Sideboard')):
            entries = [r for r in cards if r['section'] == section]
            if entries:
                lines.append(title)
                lines.extend((f'{r['quantity']} {r.get('display_name') or r['name']} ({r['set_code']}) {r['collector_number']}' for r in entries))
                lines.append('')
        app_data = {'format': 'mtg-collection-tracker-deck', 'version': 1, 'name': deck['name'], 'ruleset': deck['format'], 'notes': deck['notes'], 'cards': [{k: r[k] for k in ('card_id', 'finish', 'section', 'quantity', 'proxy')} for r in cards]}
        options = [{'label': 'MTG Arena', 'content': '\n'.join(lines), 'filename': f'{deck['name']}.txt', 'suffix': '.txt', 'file_filter': 'MTG Arena text (*.txt);;All files (*)', 'description': 'Text format with commander, deck, and sideboard sections.'}, {'label': 'App file', 'content': json.dumps(app_data, ensure_ascii=False, indent=2) + '\n', 'filename': f'{deck['name']}.mtgdeck.json', 'suffix': '.mtgdeck.json', 'file_filter': 'App deck (*.mtgdeck.json);;JSON (*.json)', 'description': 'Preserves format, finishes, sections, and proxy card indicators.'}]
        dialog = ExportPreviewDialog(self, f'{tr('Export deck')}: {deck['name']}', 'Copy or save the deck list.', options)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.result_action == 'save':
            set_widget_text(self.info, f'Export saved: {dialog.saved_path.name}')

    def deck_tools(self):
        if self.current_id is None:
            return
        DeckToolsDialog(self.decks, self.current_id, self).exec()

    def import_deck(self):
        source_dialog = ImportSourceDialog(self, target='deck')
        if source_dialog.exec() != QDialog.DialogCode.Accepted:
            return
        suggested_name = source_dialog.file_path.stem if source_dialog.file_path else 'Imported deck'
        self.import_deck_source(source_dialog.source_text(), suggested_name)

    def import_deck_source(self, source, suggested_name='Imported deck'):
        try:
            if len(source) > 25 * 1024 * 1024:
                raise ValueError('The deck file is larger than the supported 25 MB limit.')
            if not source.strip():
                raise ValueError('Paste text or open a file containing cards.')
            entries, unparsed = ([], [])
            suggested = suggested_name
            format_key = 'commander'
            notes = ''
            is_json = source.lstrip().startswith('{')
            if is_json:
                data = json.loads(source)
                if not isinstance(data, dict) or data.get('format') != 'mtg-collection-tracker-deck' or data.get('version') != 1:
                    raise ValueError('Incompatible deck file.')
                suggested, format_key, notes = (data['name'], data['ruleset'], data.get('notes', ''))
                entries = data['cards']
                if not isinstance(entries, list) or not all((isinstance(entry, dict) for entry in entries)):
                    raise ValueError('Invalid card list')
            else:
                entries, unparsed = parse_deck_text(source)
                if not entries:
                    raise ValueError('No cards were found in the list. Use one card per line, with or without a quantity.')
            dialog = DeckDetailsDialog(self, suggested, format_key if format_key in FORMATS else 'commander', notes)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            name, format_key, notes = dialog.values()
            if not name.strip():
                raise ValueError('A deck name is required.')
            flexible = not is_json
            preferred_printings = {}
            if flexible:
                choices = self.decks.compatible_inventory(entries)
                if choices:
                    printing_dialog = ImportPrintingDialog(entries, choices, self)
                    if printing_dialog.exec() != QDialog.DialogCode.Accepted:
                        return
                    preferred_printings = printing_dialog.selections()
            plan, missing, unknown = self.decks.plan_import(entries, flexible=flexible, preferred_printings=preferred_printings, compatible_options=choices if flexible else None)
            use_proxies = False
            keep_physical_inactive = False
            if missing:
                count = sum((entry[3] for entry in missing))
                answer = show_question(self, 'Missing copies', tr('{count} unassigned copies are missing. Add them as gray proxies? Choose No to skip them.').format(count=count), QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel)
                if answer == QMessageBox.StandardButton.Cancel:
                    return
                use_proxies = answer == QMessageBox.StandardButton.Yes
                if answer == QMessageBox.StandardButton.No and self.decks.can_import_inactive(plan, missing):
                    keep_physical_inactive = show_question(
                        self, 'Keep physical cards',
                        tr('Keep these physical cards in the imported deck and mark it disabled?'),
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel,
                        QMessageBox.StandardButton.No,
                    ) == QMessageBox.StandardButton.Yes
            imported_entries = plan
            if use_proxies:
                imported_entries += missing
            elif keep_physical_inactive:
                imported_entries += [(card_id, finish, section, quantity, False) for card_id, finish, section, quantity, _proxy in missing]
            deck_id = self.decks.create_deck_from_plan(
                name, format_key, notes, imported_entries, active=not keep_physical_inactive
            )
            self.open_deck(deck_id)
            self.changed.emit()
            problems = [*unknown, *unparsed]
            if problems:
                show_warning(self, 'Partial import', 'These lines could not be imported:\n' + '\n'.join(problems[:15]))
        except (OSError, ValueError, TypeError, KeyError, sqlite3.Error) as error:
            show_warning(self, 'Import deck', str(error))
