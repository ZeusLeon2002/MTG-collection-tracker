"""Local deck testing, collection organization, and table utilities."""
import json
import random
from collections import Counter
from datetime import date

from PySide6.QtCore import QRect, QSize, QTimer, Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QProgressBar, QPushButton, QSpinBox, QStackedWidget, QTabWidget,
    QTableWidget, QTableWidgetItem, QTextBrowser, QVBoxLayout, QWidget,
)

from card_browser import ImageGrid, ThumbnailLoader
from card_filters import CardFilters, matches_card
from card_languages import LANGUAGE_NAMES
from app_paths import IMAGE_CACHE_DIR
from card_viewer import CardViewer
from i18n import set_widget_text, show_warning, translate_tree, tr


class ExtrasStore:
    """Small additive tables; existing collection/deck tables stay untouched."""

    def __init__(self, store):
        self.db = store.connection
        with self.db:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS inventory_profiles (
                    card_id TEXT NOT NULL,
                    finish TEXT NOT NULL CHECK (finish IN ('Normal', 'Foil')),
                    location TEXT NOT NULL DEFAULT '',
                    condition TEXT NOT NULL DEFAULT 'Near Mint',
                    notes TEXT NOT NULL DEFAULT '',
                    date_added TEXT,
                    PRIMARY KEY(card_id, finish)
                );
                CREATE TABLE IF NOT EXISTS wishlist (
                    card_id TEXT PRIMARY KEY,
                    quantity INTEGER NOT NULL DEFAULT 1 CHECK(quantity > 0),
                    notes TEXT NOT NULL DEFAULT ''
                );
            """)

    def profile(self, card_id, finish):
        row = self.db.execute('SELECT * FROM inventory_profiles WHERE card_id=? AND finish=?', (card_id, finish)).fetchone()
        return dict(row) if row else {'card_id': card_id, 'finish': finish, 'location': '', 'condition': 'Near Mint', 'notes': ''}

    def save_profile(self, card_id, finish, location, condition, notes, date_added=''):
        if date_added:
            date_added = date.fromisoformat(date_added.strip()).isoformat()
        with self.db:
            self.db.execute('''INSERT INTO inventory_profiles(card_id,finish,location,condition,notes,date_added) VALUES (?,?,?,?,?,?)
                ON CONFLICT(card_id,finish) DO UPDATE SET location=excluded.location, condition=excluded.condition, notes=excluded.notes,
                    date_added=CASE WHEN excluded.date_added IS NULL THEN inventory_profiles.date_added ELSE excluded.date_added END''',
                (card_id, finish, location.strip(), condition, notes.strip(), date_added or None))

    def wishlist(self):
        return self.db.execute('''SELECT w.card_id,w.quantity,w.notes,c.name,c.display_name,c.set_code,c.collector_number,c.rarity,c.price_usd,
                COALESCE((SELECT SUM(i.quantity) FROM inventory i WHERE i.card_id=w.card_id),0) AS owned
            FROM wishlist w JOIN cards c ON c.card_id=w.card_id ORDER BY c.name COLLATE NOCASE''').fetchall()

    def add_wanted(self, card_id, quantity, notes=''):
        with self.db:
            self.db.execute('''INSERT INTO wishlist(card_id,quantity,notes) VALUES (?,?,?)
                ON CONFLICT(card_id) DO UPDATE SET quantity=excluded.quantity,notes=excluded.notes''', (card_id, quantity, notes.strip()))

    def remove_wanted(self, card_id):
        with self.db:
            self.db.execute('DELETE FROM wishlist WHERE card_id=?', (card_id,))


class CopyDetailsDialog(QDialog):
    """Edit metadata belonging to one physical copy."""

    CONDITIONS = ('Near Mint', 'Lightly Played', 'Moderately Played', 'Heavily Played', 'Damaged')

    def __init__(self, store, copy_row, parent=None):
        super().__init__(parent)
        self.store = store
        self.copy_row = dict(copy_row)
        title = self.copy_row.get('display_name') or self.copy_row.get('name') or 'Card copy'
        self.setWindowTitle(tr('Physical copy details') + f' · {title}')
        self.resize(520, 380)
        layout = QVBoxLayout(self)
        printing = QLabel(tr('{set_code} #{collector_number} · {finish}').format(
            set_code=self.copy_row.get('set_code', ''),
            collector_number=self.copy_row.get('collector_number', ''),
            finish=tr(self.copy_row.get('finish', 'Normal')),
        ))
        printing.setWordWrap(True)
        layout.addWidget(printing)
        if self.copy_row.get('assigned_deck'):
            section = {'main': 'Main', 'commander': 'Commander', 'sideboard': 'Sideboard'}.get(
                self.copy_row.get('assigned_section'), self.copy_row.get('assigned_section', '')
            )
            assigned = QLabel(tr('Assigned to {deck} ({section}).').format(
                deck=self.copy_row['assigned_deck'],
                section=tr(section),
            ))
            assigned.setWordWrap(True)
            layout.addWidget(assigned)
        form = QFormLayout()
        self.condition = QComboBox()
        self.condition.addItems(self.CONDITIONS)
        self.condition.setCurrentIndex(max(0, self.condition.findText(self.copy_row.get('condition', 'Near Mint'))))
        self.location = QLineEdit(self.copy_row.get('location') or '')
        self.location.setPlaceholderText('Example: Binder 2 · Page 5')
        self.date_added = QLineEdit(self.copy_row.get('date_added') or '')
        self.date_added.setPlaceholderText('YYYY-MM-DD; blank means unknown')
        self.notes = QLineEdit(self.copy_row.get('notes') or '')
        self.notes.setPlaceholderText('Alteration or physical-card details')
        self.purchase_price = QDoubleSpinBox()
        self.purchase_price.setRange(0, 999999999)
        self.purchase_price.setDecimals(2)
        self.purchase_price.setSpecialValueText(tr('Unknown'))
        self.purchase_price.setValue(float(self.copy_row.get('purchase_price') or 0))
        form.addRow('Condition', self.condition)
        form.addRow('Physical location', self.location)
        form.addRow('Date added', self.date_added)
        form.addRow('Purchase price', self.purchase_price)
        form.addRow('Notes', self.notes)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        translate_tree(self)

    def _save(self):
        price = self.purchase_price.value() or None
        try:
            self.store.update_copy_details(
                self.copy_row['copy_id'],
                condition=self.CONDITIONS[self.condition.currentIndex()],
                location=self.location.text(),
                date_added=self.date_added.text(),
                notes=self.notes.text(),
                purchase_price=price,
            )
        except ValueError as error:
            show_warning(self, 'Physical copy details', str(error))
            return
        self.accept()


class WishlistDialog(QDialog):
    def __init__(self, store, extras, parent=None):
        super().__init__(parent)
        self.store, self.extras = store, extras
        self.setWindowTitle('Wishlist and missing cards')
        self.resize(760, 500)
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText('Search the local catalog…')
        self.search_button = QPushButton('Search')
        self.search_button.clicked.connect(self.search)
        row.addWidget(self.query, 1)
        row.addWidget(self.search_button)
        layout.addLayout(row)
        self.matches = QComboBox()
        layout.addWidget(self.matches)
        controls = QHBoxLayout()
        self.quantity = QSpinBox()
        self.quantity.setRange(1, 9999)
        controls.addWidget(QLabel('Quantity'))
        self.notes = QLineEdit()
        self.notes.setPlaceholderText('Optional note')
        add = QPushButton('Add / update')
        add.clicked.connect(self.add)
        controls.addWidget(self.quantity)
        controls.addWidget(self.notes, 1)
        controls.addWidget(add)
        layout.addLayout(controls)
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(['Card', 'Printing', 'Rarity', 'Wanted', 'Owned copies', 'Still needed', 'Est. value (USD)', 'Notes'])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        layout.addWidget(self.table, 1)
        remove = QPushButton('Remove selected')
        remove.clicked.connect(self.remove)
        layout.addWidget(remove)
        self.refresh()
        translate_tree(self)

    def search(self):
        self.matches.clear()
        for card in self.store.search_cards(self.query.text(), limit=100):
            label = f"{card['display_name'] or card['name']} · {card['set_code']} #{card['collector_number']} · {card['lang'].upper()}"
            self.matches.addItem(label, card['card_id'])

    def add(self):
        if self.matches.currentIndex() < 0:
            self.search()
        if self.matches.currentIndex() >= 0:
            self.extras.add_wanted(self.matches.currentData(), self.quantity.value(), self.notes.text())
            self.refresh()

    def refresh(self):
        rows = self.extras.wishlist()
        self.table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            needed = max(0, row['quantity'] - row['owned'])
            price = row['price_usd']
            estimate = f"${price * needed:,.2f}" if price is not None else '—'
            values = (row['display_name'] or row['name'], f"{row['set_code']} #{row['collector_number']}", tr(row['rarity']), row['quantity'], row['owned'], needed, estimate, row['notes'])
            for column, value in enumerate(values):
                self.table.setItem(index, column, QTableWidgetItem(str(value)))
            self.table.item(index, 0).setData(Qt.ItemDataRole.UserRole, row['card_id'])

    def remove(self):
        row_index = self.table.currentRow()
        if row_index >= 0:
            self.extras.remove_wanted(self.table.item(row_index, 0).data(Qt.ItemDataRole.UserRole))
            self.refresh()


class CollectionProgressDialog(QDialog):
    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.store = store
        self.setWindowTitle('Collection progress')
        self.resize(1180, 820)
        self._owns_loader = not bool(getattr(parent, 'thumb_loader', None))
        self.loader = getattr(parent, 'thumb_loader', None) or ThumbnailLoader(IMAGE_CACHE_DIR, self)
        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        heading = QLabel('Collection progress')
        heading.setObjectName('viewTitle')
        header.addWidget(heading, 1)
        header.addWidget(QLabel('Set / expansion'))
        self.set_code = QComboBox()
        sets = store.connection.execute('SELECT set_code, MIN(set_name) AS set_name FROM cards GROUP BY set_code ORDER BY set_code').fetchall()
        for row in sets:
            self.set_code.addItem(f"{row['set_code'].upper()} · {row['set_name']}", row['set_code'])
        self._saved_progress_state = self._load_progress_state()
        saved_set = self._saved_progress_state.get('set_code')
        if saved_set:
            saved_index = self.set_code.findData(saved_set)
            if saved_index >= 0:
                self.set_code.setCurrentIndex(saved_index)
        header.addWidget(self.set_code, 2)
        layout.addLayout(header)
        self.filters = CardFilters('Filter this set…')
        # These are the supported Scryfall language codes. Build the language
        # menu once; querying DISTINCT over the full catalog on every filter
        # refresh stalls large local catalogs.
        self.filters.set_available_languages(LANGUAGE_NAMES)
        self.rarity = self.filters.rarity
        layout.addWidget(self.filters)
        ownership_row = QHBoxLayout()
        ownership_row.addWidget(QLabel('Ownership'))
        self.ownership = QComboBox()
        self.ownership.addItem('All cards', 'all')
        self.ownership.addItem('Owned', 'owned')
        self.ownership.addItem('Missing', 'missing')
        ownership_row.addWidget(self.ownership)
        ownership_row.addSpacing(14)
        ownership_row.addWidget(QLabel('Sort by'))
        self.sort_order = QComboBox()
        for label, key in (
            ('Name A–Z', 'name_asc'), ('Name Z–A', 'name_desc'),
            ('Collector number', 'collector'), ('Rarity', 'rarity'),
            ('Color identity', 'color'), ('Finish', 'finish'),
            ('Owned first', 'owned_first'), ('Missing first', 'missing_first'),
            ('Market price: low to high', 'price_asc'), ('Market price: high to low', 'price_desc'),
        ):
            self.sort_order.addItem(label, key)
        ownership_row.addWidget(self.sort_order)
        ownership_row.addStretch(1)
        layout.addLayout(ownership_row)
        self.summary = QLabel()
        self.summary.setObjectName('summary')
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setFormat('%p%')
        layout.addWidget(self.progress)
        self.cards_stack = QStackedWidget()
        self.grid = ImageGrid(self.loader, self)
        self.cards_stack.addWidget(self.grid)
        empty = QWidget()
        empty_layout = QVBoxLayout(empty)
        empty_layout.addStretch(1)
        self.empty_title = QLabel('No cards match these filters')
        self.empty_title.setObjectName('emptyTitle')
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_detail = QLabel('Try removing a filter or choosing another set.')
        self.empty_detail.setObjectName('emptyDetail')
        self.empty_detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(self.empty_title)
        empty_layout.addWidget(self.empty_detail)
        empty_layout.addStretch(1)
        self.cards_stack.addWidget(empty)
        layout.addWidget(self.cards_stack, 1)
        self.selected_card = QLabel()
        self.selected_card.setObjectName('status')
        layout.addWidget(self.selected_card)
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(140)
        self._refresh_timer.timeout.connect(self._progress_state_changed)
        self.set_code.currentIndexChanged.connect(self._schedule_progress_refresh)
        self.filters.changed.connect(self._schedule_progress_refresh)
        self.ownership.currentIndexChanged.connect(self._schedule_progress_refresh)
        self.sort_order.currentIndexChanged.connect(self._schedule_progress_refresh)
        self.grid.selected.connect(self._select_card)
        self.grid.activated.connect(self._open_full_screen)
        self.image_dir = getattr(parent, 'image_dir', IMAGE_CACHE_DIR)
        self._viewer = None
        self.refresh()
        translate_tree(self)

    def _load_progress_state(self):
        raw = self.store.get_preference('collection_progress_state', '')
        try:
            state = json.loads(raw) if raw else {}
        except (TypeError, ValueError):
            state = {}
        return state if isinstance(state, dict) else {}

    def _schedule_progress_refresh(self, *_args):
        self._refresh_timer.start()

    def _progress_state_changed(self):
        self.refresh()
        self._save_progress_state()

    def _save_progress_state(self):
        state = {
            'set_code': self.set_code.currentData(),
            'filters': self.filters.values(),
            'ownership': self.ownership.currentData(),
            'sort': self.sort_order.currentData(),
        }
        self.store.set_preference('collection_progress_state', json.dumps(state, ensure_ascii=False))

    def _select_card(self, row):
        if not row:
            return
        if row.get('missing'):
            message = tr('Missing {finish} copy').format(finish=tr(row.get('finish', 'Normal')))
        else:
            message = tr('Owned copies: {count}').format(count=row.get('owned_quantity', 0))
        self.selected_card.setText(f"{row.get('display_name') or row.get('name')} · {message}")

    def _open_full_screen(self, row):
        if not row:
            return
        preview = None
        origin_rect = QRect()
        item = self.grid.currentItem()
        if item is not None:
            item_rect = self.grid.visualItemRect(item)
            image_rect = QRect(
                item_rect.left() + (item_rect.width() - 116) // 2,
                item_rect.top() + 12,
                116,
                162,
            )
            origin_rect = QRect(self.grid.viewport().mapToGlobal(image_rect.topLeft()), image_rect.size())
            preview = item.icon().pixmap(QSize(116, 162))
        viewer = CardViewer(
            self, row['card_id'], self.image_dir, preview=preview,
            foil=row.get('finish') == 'Foil',
            double_faced=' // ' in str(row.get('name') or ''),
            origin_rect=origin_rect,
        )
        self._viewer = viewer
        viewer.finished.connect(lambda _result: setattr(self, '_viewer', None))
        viewer.showFullScreen()

    def refresh(self, *_):
        code, rarity = self.set_code.currentData(), self.rarity.currentData()
        if not code:
            self.progress.setValue(0)
            set_widget_text(self.summary, 'Download the card catalog to track set completion.')
            set_widget_text(self.empty_title, 'No card sets are available')
            set_widget_text(self.empty_detail, 'Update the catalog, then reopen collection progress.')
            self.grid.set_rows([])
            self.cards_stack.setCurrentIndex(1)
            return
        database_rows = self.store.connection.execute('''SELECT c.*,
                COALESCE(i.owned_quantity,0) AS owned_quantity,
                COALESCE(i.normal_quantity,0) AS normal_quantity,
                COALESCE(i.foil_quantity,0) AS foil_quantity,
                CASE WHEN i.card_id IS NULL THEN 1 ELSE 0 END AS missing,
                CASE WHEN EXISTS (SELECT 1 FROM deck_cards d WHERE d.card_id=c.card_id) THEN 1 ELSE 0 END AS in_deck
            FROM cards c LEFT JOIN (
                SELECT card_id,SUM(quantity) AS owned_quantity,
                    SUM(CASE WHEN finish='Normal' THEN quantity ELSE 0 END) AS normal_quantity,
                    SUM(CASE WHEN finish='Foil' THEN quantity ELSE 0 END) AS foil_quantity
                FROM inventory GROUP BY card_id
            ) i ON i.card_id=c.card_id
            WHERE c.set_code=? ORDER BY c.name COLLATE NOCASE,c.collector_number,c.lang''', (code,)).fetchall()
        foil_copies_by_card = {}
        for copy in self.store.connection.execute('''SELECT i.copy_id,i.card_id,i.condition,i.location,i.date_added,i.notes,i.purchase_price
            FROM inventory_copies i JOIN cards c ON c.card_id=i.card_id
            WHERE c.set_code=? AND i.finish='Foil'
            ORDER BY c.name COLLATE NOCASE,c.collector_number,i.copy_id''', (code,)):
            foil_copies_by_card.setdefault(copy['card_id'], []).append(dict(copy))
        if self._saved_progress_state:
            saved_filters = self._saved_progress_state.get('filters')
            if isinstance(saved_filters, dict):
                self.filters.restore(saved_filters, emit=False)
            saved_ownership = self._saved_progress_state.get('ownership')
            if saved_ownership is not None:
                index = self.ownership.findData(saved_ownership)
                if index >= 0:
                    self.ownership.blockSignals(True)
                    self.ownership.setCurrentIndex(index)
                    self.ownership.blockSignals(False)
            saved_sort = self._saved_progress_state.get('sort')
            if saved_sort is not None:
                index = self.sort_order.findData(saved_sort)
                if index >= 0:
                    self.sort_order.blockSignals(True)
                    self.sort_order.setCurrentIndex(index)
                    self.sort_order.blockSignals(False)
            self._saved_progress_state = {}
        else:
            stored_languages = self.store.get_preference('card_filter_languages', '')
            selected_languages = [code for code in stored_languages.split(',') if code] if stored_languages else None
            if selected_languages is not None:
                self.filters.languages.set_selected_languages(selected_languages, emit=False)
        criteria = self.filters.values()
        ownership = self.ownership.currentData()
        rows = []
        visible_variants = 0
        owned_variants = 0
        finish_filter = criteria['finish']
        for source in database_rows:
            row = dict(source)
            if rarity and row['rarity'] != rarity:
                continue
            criteria_without_finish = dict(criteria, finish='')
            if not matches_card(row, criteria_without_finish):
                continue
            finishes = (finish_filter,) if finish_filter else ('Normal', 'Foil')
            for finish in finishes:
                available_key = 'foil_available' if finish == 'Foil' else 'nonfoil_available'
                if not row.get(available_key):
                    continue
                owned_quantity = row['foil_quantity'] if finish == 'Foil' else row['normal_quantity']
                missing = owned_quantity == 0
                if (ownership == 'owned' and missing) or (ownership == 'missing' and not missing):
                    continue
                visible_variants += 1
                owned_variants += int(not missing)
                base = dict(row, finish=finish, missing=missing)
                if missing:
                    rows.append(dict(base, owned_quantity=0))
                elif finish == 'Normal':
                    rows.append(dict(base, quantity=owned_quantity, owned_quantity=owned_quantity))
                else:
                    for copy in foil_copies_by_card.get(row['card_id'], []):
                        rows.append(dict(base, copy_id=copy['copy_id'], quantity=1, owned_quantity=1,
                                         condition=copy['condition'], location=copy['location'], date_added=copy['date_added'],
                                         notes=copy['notes'], purchase_price=copy['purchase_price']))
        rarity_order = {'common': 0, 'uncommon': 1, 'rare': 2, 'mythic': 3, 'special': 4}
        sort_key = self.sort_order.currentData()
        if sort_key == 'name_desc':
            rows.sort(key=lambda item: (str(item.get('display_name') or item['name']).casefold(), item.get('finish', '')), reverse=True)
        elif sort_key == 'collector':
            rows.sort(key=lambda item: (item['collector_number'].casefold(), str(item.get('display_name') or item['name']).casefold()))
        elif sort_key == 'rarity':
            rows.sort(key=lambda item: (rarity_order.get(item['rarity'], 99), str(item.get('display_name') or item['name']).casefold()))
        elif sort_key == 'color':
            rows.sort(key=lambda item: (item.get('color_identity') or '', str(item.get('display_name') or item['name']).casefold()))
        elif sort_key == 'finish':
            rows.sort(key=lambda item: (item.get('finish') != 'Foil', str(item.get('display_name') or item['name']).casefold()))
        elif sort_key == 'owned_first':
            rows.sort(key=lambda item: (bool(item.get('missing')), str(item.get('display_name') or item['name']).casefold()))
        elif sort_key == 'missing_first':
            rows.sort(key=lambda item: (not bool(item.get('missing')), str(item.get('display_name') or item['name']).casefold()))
        elif sort_key in {'price_asc', 'price_desc'}:
            def market_price(item):
                return item.get('price_foil_usd') if item.get('finish') == 'Foil' else item.get('price_usd')
            descending = sort_key == 'price_desc'
            rows.sort(key=lambda item: (
                market_price(item) is None,
                -(market_price(item) or 0) if descending else (market_price(item) or 0),
            ))
        else:
            rows.sort(key=lambda item: (str(item.get('display_name') or item['name']).casefold(), item.get('finish', '')))
        percent = (100 * owned_variants / visible_variants) if visible_variants else 0
        self.progress.setValue(round(percent))
        self.summary.setText(tr('Finishes owned: {owned} of {total} visible ({percent:.1f}%).').format(owned=owned_variants, total=visible_variants, percent=percent))
        self.grid.set_rows(rows)
        self.cards_stack.setCurrentIndex(0 if rows else 1)
        set_widget_text(self.empty_title, 'No cards match these filters' if database_rows else 'This set has no catalog entries')
        set_widget_text(self.empty_detail, 'Try removing a filter or choosing another set.' if database_rows else 'Choose another set from the catalog.')
        self.selected_card.clear()

    def closeEvent(self, event):
        self._refresh_timer.stop()
        self._save_progress_state()
        if self._owns_loader:
            self.loader.stop()
        super().closeEvent(event)


class TableToolsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Table tools')
        self.resize(420, 320)
        self.counters = {'Poison': 0, 'Energy': 0, 'Experience': 0, 'Commander damage': 0}
        layout = QVBoxLayout(self)
        self.life_totals = []
        for number in range(1, 5):
            line = QHBoxLayout()
            label = QLabel(tr('Player {number}').format(number=number))
            life = QSpinBox()
            life.setRange(-999, 999)
            life.setValue(20)
            down, up = QPushButton('−'), QPushButton('+')
            down.clicked.connect(lambda _checked=False, field=life: field.setValue(field.value() - 1))
            up.clicked.connect(lambda _checked=False, field=life: field.setValue(field.value() + 1))
            self.life_totals.append(life)
            line.addWidget(label, 1)
            line.addWidget(down)
            line.addWidget(life)
            line.addWidget(up)
            layout.addLayout(line)
        self.rows = {}
        for name in self.counters:
            line = QHBoxLayout()
            label = QLabel(f'{tr(name)}: 0')
            self.rows[name] = label
            down, up = QPushButton('−'), QPushButton('+')
            down.clicked.connect(lambda _checked=False, key=name: self.change(key, -1))
            up.clicked.connect(lambda _checked=False, key=name: self.change(key, 1))
            line.addWidget(label, 1)
            line.addWidget(down)
            line.addWidget(up)
            layout.addLayout(line)
        die = QPushButton('Roll a d20')
        self.roll_result = QLabel('—')
        die.clicked.connect(lambda: self.roll_result.setText(str(random.randint(1, 20))))
        line = QHBoxLayout()
        line.addWidget(die)
        line.addWidget(self.roll_result)
        layout.addLayout(line)
        translate_tree(self)

    def change(self, key, amount):
        self.counters[key] = max(0, self.counters[key] + amount)
        self.rows[key].setText(f'{tr(key)}: {self.counters[key]}')


def deck_statistics(rows):
    curve, types, mana_costs, production = Counter(), Counter(), Counter(), Counter()
    total = 0
    token_names = set()
    known = 0
    for row in rows:
        if row['section'] == 'sideboard':
            continue
        quantity = int(row['quantity'])
        payload = {}
        try:
            payload = json.loads(row['payload']) if row['payload'] else {}
        except (ValueError, TypeError):
            pass
        total += quantity
        if payload:
            known += quantity
        if payload and payload.get('cmc') is not None:
            cmc = int(float(payload.get('cmc') or 0))
            curve[min(cmc, 7)] += quantity
        type_line = str(payload.get('type_line') or '')
        for category in ('Creature', 'Instant', 'Sorcery', 'Artifact', 'Enchantment', 'Planeswalker', 'Land', 'Battle'):
            if category.casefold() in type_line.casefold():
                types[category] += quantity
        mana_cost = str(payload.get('mana_cost') or '')
        for symbol, color in (('W', 'White'), ('U', 'Blue'), ('B', 'Black'), ('R', 'Red'), ('G', 'Green')):
            if f'{{{symbol}}}' in mana_cost:
                mana_costs[color] += quantity
        for symbol, color in (('W', 'White'), ('U', 'Blue'), ('B', 'Black'), ('R', 'Red'), ('G', 'Green'), ('C', 'Colorless')):
            if symbol in (payload.get('produced_mana') or []):
                production[color] += quantity
        for part in payload.get('all_parts', []) or []:
            if part.get('component') == 'token':
                token_names.add(part.get('name', 'Token'))
    return {'total': total, 'known': known, 'curve': curve, 'types': types, 'mana_costs': mana_costs, 'production': production, 'tokens': sorted(token_names)}


class DeckToolsDialog(QDialog):
    def __init__(self, deck_store, deck_id, parent=None):
        super().__init__(parent)
        self.decks = deck_store
        self.deck_id = deck_id
        self.deck = self.decks.deck(deck_id)
        self.setWindowTitle(self.deck['name'])
        self.resize(680, 560)
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        self._build_stats_tab()
        self._build_simulator_tab()
        self._build_compare_tab()
        translate_tree(self)

    def _build_stats_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        stats = deck_statistics(self.decks.cards(self.deck_id))
        curve_max = max(stats['curve'].values(), default=0)
        curve_text = '\n'.join(
            f"{key if key < 7 else '7+'}: {'█' * (round(18 * stats['curve'][key] / curve_max) if curve_max else 0)} ×{stats['curve'][key]}"
            for key in range(8)
        )
        text = [tr('Main deck cards: {count}').format(count=stats['total']), tr('Cards with cached rules: {count}').format(count=stats['known']), '', tr('Mana value curve'), curve_text, '', tr('Card types')]
        text.extend(f'{tr(kind)}: {count}' for kind, count in sorted(stats['types'].items()))
        text.extend(['', tr('Mana colors in costs')])
        text.extend(f'{tr(color)}: {count}' for color, count in sorted(stats['mana_costs'].items()))
        text.extend(['', tr('Mana production (known rules)')])
        text.extend(f'{tr(color)}: {count}' for color, count in sorted(stats['production'].items()))
        text.extend(['', tr('Tokens produced') + ': ' + (', '.join(stats['tokens']) if stats['tokens'] else tr('No token data in cached rules'))])
        browser = QTextBrowser()
        browser.setPlainText('\n'.join(text))
        layout.addWidget(browser)
        self.tabs.addTab(page, 'Stats')

    def _build_simulator_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        self.deck_pool = []
        for row in self.decks.cards(self.deck_id):
            if row['section'] == 'sideboard':
                continue
            name = row['display_name'] or row['name']
            self.deck_pool.extend([name] * int(row['quantity']))
        self.hand = QListWidget()
        self.sim_status = QLabel(tr('Start a goldfish hand to test your opening draw.'))
        layout.addWidget(self.sim_status)
        layout.addWidget(self.hand, 1)
        controls = QHBoxLayout()
        start = QPushButton('Shuffle and draw 7')
        draw = QPushButton('Draw one')
        mulligan = QPushButton('Mulligan')
        start.clicked.connect(self.start_hand)
        draw.clicked.connect(self.draw_one)
        mulligan.clicked.connect(self.mulligan)
        for button in (start, draw, mulligan):
            controls.addWidget(button)
        layout.addLayout(controls)
        self.library = []
        self.tabs.addTab(page, 'Goldfish')

    def start_hand(self):
        if not self.deck_pool:
            self.sim_status.setText(tr('Add cards to the main deck before simulating.'))
            return
        self.library = list(self.deck_pool)
        random.shuffle(self.library)
        self.hand.clear()
        for _ in range(min(7, len(self.library))):
            self.hand.addItem(self.library.pop())
        self._sim_status()

    def draw_one(self):
        if self.library:
            self.hand.addItem(self.library.pop())
        self._sim_status()

    def mulligan(self):
        self.start_hand()

    def _sim_status(self):
        self.sim_status.setText(tr('Cards in hand: {hand} · Library: {library}').format(hand=self.hand.count(), library=len(self.library)))

    def _build_compare_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        self.other_deck = QComboBox()
        self.other_ids = []
        for deck in self.decks.decks():
            if deck['id'] != self.deck_id:
                self.other_ids.append(deck['id'])
                self.other_deck.addItem(deck['name'])
        self.compare = QTextBrowser()
        compare_button = QPushButton('Compare decks')
        compare_button.clicked.connect(self.compare_decks)
        layout.addWidget(QLabel('Choose another saved deck to find shared cards and copy differences.'))
        layout.addWidget(self.other_deck)
        layout.addWidget(compare_button)
        layout.addWidget(self.compare, 1)
        self.tabs.addTab(page, 'Compare')
        self.compare_decks()

    def compare_decks(self):
        if not self.other_ids:
            self.compare.setPlainText(tr('Create another deck to compare lists.'))
            return
        other_id = self.other_ids[self.other_deck.currentIndex()]
        def totals(deck_id):
            result = {}
            for row in self.decks.cards(deck_id):
                if row['section'] == 'sideboard':
                    continue
                key = row['oracle_id'] or row['name'].casefold()
                result[key] = (row['display_name'] or row['name'], result.get(key, (None, 0))[1] + int(row['quantity']))
            return result
        left, right = totals(self.deck_id), totals(other_id)
        shared = sorted(set(left) & set(right), key=lambda key: left[key][0].casefold())
        only_left = sorted(set(left) - set(right), key=lambda key: left[key][0].casefold())
        only_right = sorted(set(right) - set(left), key=lambda key: right[key][0].casefold())
        lines = [tr('Shared cards')]
        lines.extend(f"{left[k][0]} · {left[k][1]} / {right[k][1]}" for k in shared)
        lines.extend(['', tr('Only in {deck}').format(deck=self.deck['name'])])
        lines.extend(f"{left[k][0]} ×{left[k][1]}" for k in only_left)
        lines.extend(['', tr('Only in {deck}').format(deck=self.other_deck.currentText())])
        lines.extend(f"{right[k][0]} ×{right[k][1]}" for k in only_right)
        self.compare.setPlainText('\n'.join(lines))
