"""Shared card search controls for tables and grids."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtCore import QSize
from PySide6.QtGui import QAction
from appearance import mono_icon
from card_languages import language_name
from i18n import tr, translate_tree
from PySide6.QtWidgets import QComboBox, QFormLayout, QHBoxLayout, QLineEdit, QMenu, QPushButton, QToolButton, QVBoxLayout, QWidget, QWidgetAction

class LanguageFilterButton(QToolButton):
    changed = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.available = []
        self.selected = None
        self.actions_by_code = {}
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu = QMenu(self)
        self.setMenu(self.menu)
        self.setToolTip('Languages')
        self._update_label()

    def set_available_languages(self, languages):
        previous = self.selected
        self.available = sorted({str(code).lower() for code in languages if code})
        self.menu.clear()
        self.actions_by_code.clear()
        all_action = self.menu.addAction('All languages')
        all_action.triggered.connect(lambda: self.set_selected_languages(None))
        none_action = self.menu.addAction('None')
        none_action.triggered.connect(lambda: self.set_selected_languages(set()))
        self.menu.addSeparator()
        for code in self.available:
            action = QAction(f'{language_name(code)} ({code.upper()})', self.menu)
            action.setCheckable(True)
            action.toggled.connect(lambda checked, value=code: self._toggle_language(value, checked))
            self.menu.addAction(action)
            self.actions_by_code[code] = action
        if previous is not None:
            previous = set(previous) & set(self.available)
        self.set_selected_languages(previous, emit=False)

    def _toggle_language(self, code, checked):
        selected = set(self.available) if self.selected is None else set(self.selected)
        if checked:
            selected.add(code)
        else:
            selected.discard(code)
        if selected == set(self.available):
            selected = None
        self.set_selected_languages(selected)

    def set_selected_languages(self, languages, emit=True):
        selected = None if languages is None else {str(code).lower() for code in languages} & set(self.available)
        if selected is not None and selected == set(self.available):
            selected = None
        self.selected = selected
        for code, action in self.actions_by_code.items():
            action.blockSignals(True)
            action.setChecked(selected is None or code in selected)
            action.blockSignals(False)
        self._update_label()
        if emit:
            self.changed.emit(self.selected_languages())

    def selected_languages(self):
        return None if self.selected is None else sorted(self.selected)

    def _update_label(self):
        if self.selected is None:
            label = tr('All')
        elif not self.selected:
            label = tr('None')
        else:
            label = ', '.join((code.upper() for code in sorted(self.selected)))
        self.setText(label)

class CardFilters(QWidget):
    changed = Signal()
    submitted = Signal()

    def __init__(self, placeholder='Search cards…', parent=None):
        super().__init__(parent)
        bar = QHBoxLayout(self)
        bar.setContentsMargins(0, 0, 0, 0)
        self.query = QLineEdit()
        self.query.setPlaceholderText(placeholder)
        bar.addWidget(self.query, 1)
        self.button = QToolButton()
        self.button.setIcon(mono_icon('filter', 'dark'))
        self.button.setIconSize(QSize(18, 18))
        self.button.setToolTip('Filters')
        self.button.setAccessibleName('Filters')
        self.button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.button)
        panel = QWidget()
        layout = QVBoxLayout(panel)
        form = QFormLayout()
        self.color = self._combo((('All', ''), ('White', 'W'), ('Blue', 'U'), ('Black', 'B'), ('Red', 'R'), ('Green', 'G'), ('Colorless', 'C')))
        self.rarity = self._combo((('All', ''), ('Common', 'common'), ('Uncommon', 'uncommon'), ('Rare', 'rare'), ('Mythic', 'mythic'), ('Special', 'special')))
        self.finish = self._combo((('All', ''), ('Normal', 'Normal'), ('Foil', 'Foil')))
        self.usage = self._combo((('All', ''), ('In decks', 'assigned'), ('Unassigned', 'free')))
        self.languages = LanguageFilterButton()
        self.languages.changed.connect(self._changed)
        self.edition = QLineEdit()
        self.edition.setPlaceholderText('Code or name')
        for label, widget in (('Color', self.color), ('Rarity', self.rarity), ('Set', self.edition), ('Finish', self.finish), ('Assignment', self.usage), ('Language', self.languages)):
            form.addRow(label, widget)
        layout.addLayout(form)
        clear = QPushButton('Clear filters')
        clear.clicked.connect(self.clear)
        layout.addWidget(clear)
        action = QWidgetAction(menu)
        action.setDefaultWidget(panel)
        menu.addAction(action)
        self.button.setMenu(menu)
        self.theme = 'dark'
        bar.addWidget(self.button)
        self.query.textChanged.connect(self._changed)
        self.query.returnPressed.connect(self.submitted)
        self.edition.textChanged.connect(self._changed)
        for combo in (self.color, self.rarity, self.finish, self.usage):
            combo.currentIndexChanged.connect(self._changed)
        translate_tree(self)

    @staticmethod
    def _combo(values):
        combo = QComboBox()
        for label, value in values:
            combo.addItem(label, value)
        return combo

    def _changed(self, *_args):
        values = self.values()
        active = any((values[key] for key in ('color', 'rarity', 'edition', 'finish', 'usage')))
        active = active or values['languages'] is not None
        self.button.setProperty('filtersActive', active)
        self.button.setToolTip(tr('Filters active' if active else 'Filters'))
        self.changed.emit()

    def set_theme(self, mode):
        self.theme = mode
        self.button.setIcon(mono_icon('filter', mode))

    def values(self):
        return {'query': self.query.text().strip(), 'color': self.color.currentData() or '', 'rarity': self.rarity.currentData() or '', 'edition': self.edition.text().strip(), 'finish': self.finish.currentData() or '', 'usage': self.usage.currentData() or '', 'languages': self.languages.selected_languages()}

    def set_available_languages(self, languages):
        self.languages.set_available_languages(languages)

    def clear(self):
        self.query.clear()
        self.edition.clear()
        for combo in (self.color, self.rarity, self.finish, self.usage):
            combo.setCurrentIndex(0)
        self.languages.set_selected_languages(None)
        self._changed()

    def restore(self, values, emit=True):
        widgets = (self.query, self.edition, self.color, self.rarity, self.finish, self.usage)
        for widget in widgets:
            widget.blockSignals(True)
        try:
            self.query.setText(str(values.get('query', '')))
            self.edition.setText(str(values.get('edition', '')))
            for key, combo in (('color', self.color), ('rarity', self.rarity), ('finish', self.finish), ('usage', self.usage)):
                combo.setCurrentIndex(max(0, combo.findData(values.get(key, ''))))
            self.languages.set_selected_languages(values.get('languages'))
        finally:
            for widget in widgets:
                widget.blockSignals(False)
        if emit:
            self._changed()

def matches_card(row, filters):
    query = filters['query'].casefold()
    if query and (not any((query in str(row.get(k, '')).casefold() for k in ('name', 'display_name', 'set_code', 'set_name', 'collector_number')))):
        return False
    edition = filters['edition'].casefold()
    if edition and (not any((edition in str(row.get(k, '')).casefold() for k in ('set_code', 'set_name')))):
        return False
    color = filters['color']
    identity = row.get('color_identity') or ''
    if color and (color == 'C' and identity or (color != 'C' and color not in identity)):
        return False
    if filters['rarity'] and row.get('rarity') != filters['rarity']:
        return False
    finish = filters['finish']
    if finish:
        if 'finish' in row:
            if row['finish'] != finish:
                return False
        elif not row.get('foil_available' if finish == 'Foil' else 'nonfoil_available'):
            return False
    usage = filters['usage']
    if usage:
        assigned = row.get('in_deck', bool(row.get('deck_usage') and row['deck_usage'] != '—'))
        if (usage == 'assigned') != bool(assigned):
            return False
    languages = filters.get('languages')
    if languages is not None and str(row.get('lang') or '').lower() not in languages:
        return False
    return True
