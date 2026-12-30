"""Styled dialogs for importing and exporting collection or deck text."""
from pathlib import Path
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QRadioButton, QTabWidget, QVBoxLayout, QWidget
from i18n import show_warning, translate_tree, tr

class FileDropArea(QFrame):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.path = None
        self.setAcceptDrops(True)
        self.setObjectName('fileDropArea')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 30, 28, 30)
        layout.setSpacing(12)
        self.icon = QLabel('↥')
        self.icon.setObjectName('fileDropIcon')
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.icon)
        self.title = QLabel('Select or drag a file here')
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setObjectName('fileDropTitle')
        layout.addWidget(self.title)
        self.detail = QLabel('TXT, JSON, MTG Collection Tracker, or MTG Arena')
        self.detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail.setObjectName('fileDropDetail')
        layout.addWidget(self.detail)
        self.browse = QPushButton('Choose file…')
        self.browse.clicked.connect(self.choose_file)
        layout.addWidget(self.browse, 0, Qt.AlignmentFlag.AlignHCenter)

    def choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, tr('Select a file to import'), '', tr('Supported files (*.txt *.json *.mtgcollection.json *.mtgdeck.json);;All files (*)'))
        if path:
            self.set_path(path)

    def set_path(self, path):
        self.path = Path(path)
        self.title.setText(self.path.name)
        self.detail.setText(str(self.path))

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and any((url.isLocalFile() for url in event.mimeData().urls())):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        files = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if files:
            self.set_path(files[0])
            event.acceptProposedAction()

class ImportSourceDialog(QDialog):
    """Choose an import destination and supply a file or pasted text."""

    def __init__(self, parent=None, target=None):
        super().__init__(parent)
        self.setWindowTitle('Import a collection or deck')
        self.resize(650, 500)
        self._target_fixed = target
        self.file_path = None
        root = QVBoxLayout(self)
        root.setSpacing(14)
        if target is None:
            root.addWidget(QLabel('What would you like to import?'))
            self.destination = QComboBox()
            self.destination.addItem('Collection', 'collection')
            self.destination.addItem('Deck', 'deck')
            root.addWidget(self.destination)
        else:
            self.destination = None
            root.addWidget(QLabel('Import deck' if target == 'deck' else 'Import collection'))
        self.source_tabs = QTabWidget()
        file_page = QWidget()
        file_layout = QVBoxLayout(file_page)
        self.drop_area = FileDropArea(self)
        file_layout.addWidget(self.drop_area, 1)
        self.source_tabs.addTab(file_page, 'File')
        text_page = QWidget()
        text_layout = QVBoxLayout(text_page)
        text_layout.addWidget(QLabel('Paste a card list or content exported by the app here.'))
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText('Example: 4 Lightning Bolt (M10) 146')
        text_layout.addWidget(self.text, 1)
        self.source_tabs.addTab(text_page, 'Paste text')
        root.addWidget(self.source_tabs, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText('Import')
        buttons.accepted.connect(self._accept_source)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        translate_tree(self)

    @property
    def target(self):
        if self._target_fixed:
            return self._target_fixed
        return self.destination.currentData()

    def _accept_source(self):
        if self.source_tabs.currentIndex() == 0:
            if not self.drop_area.path:
                self.drop_area.title.setText(tr('Choose or drag a file before continuing'))
                return
            self.file_path = self.drop_area.path
            try:
                self.text.setPlainText(self.file_path.read_text(encoding='utf-8-sig'))
            except (OSError, UnicodeError):
                self.text.setPlainText('')
        elif not self.text.toPlainText().strip():
            return
        self.accept()

    def source_text(self):
        return self.text.toPlainText()

class ExportPreviewDialog(QDialog):
    """Format selector, live text preview, and copy/save actions."""

    def __init__(self, parent, title, subtitle, options, default=0):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(680, 600)
        self.options = list(options)
        self.result_action = None
        self.saved_path = None
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(12)
        self.heading = QLabel(title)
        self.heading.setObjectName('summary')
        root.addWidget(self.heading)
        self.subtitle = QLabel(subtitle)
        root.addWidget(self.subtitle)
        root.addWidget(QLabel('Format'))
        formats = QHBoxLayout()
        self.group = QButtonGroup(self)
        self.radios = []
        for index, option in enumerate(self.options):
            radio = QRadioButton(option['label'])
            self.group.addButton(radio, index)
            formats.addWidget(radio)
            self.radios.append(radio)
            radio.toggled.connect(self._refresh_preview)
        formats.addStretch()
        root.addLayout(formats)
        self.description = QLabel()
        self.description.setWordWrap(True)
        root.addWidget(self.description)
        root.addWidget(QLabel('Preview'))
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        root.addWidget(self.preview, 1)
        actions = QHBoxLayout()
        actions.addStretch()
        self.save_button = QPushButton('Download…')
        self.copy_button = QPushButton('Copy')
        cancel = QPushButton('Close')
        self.save_button.clicked.connect(self._save)
        self.copy_button.clicked.connect(self._copy)
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        actions.addWidget(self.save_button)
        actions.addWidget(self.copy_button)
        root.addLayout(actions)
        if self.radios:
            self.radios[max(0, min(default, len(self.radios) - 1))].setChecked(True)
        translate_tree(self)
        self._refresh_preview()

    def selected_option(self):
        index = self.group.checkedId()
        return self.options[index] if 0 <= index < len(self.options) else self.options[0]

    def _refresh_preview(self, *_args):
        if not self.options:
            return
        option = self.selected_option()
        self.description.setText(tr(option.get('description', '')))
        self.preview.setPlainText(option.get('content', ''))
        nonempty = bool(option.get('content', '').strip())
        self.save_button.setEnabled(nonempty)
        self.copy_button.setEnabled(nonempty)

    def _copy(self):
        QApplication.clipboard().setText(self.selected_option().get('content', ''))
        self.result_action = 'copy'
        self.accept()

    def _save(self):
        option = self.selected_option()
        path, _ = QFileDialog.getSaveFileName(self, tr('Save export'), option.get('filename', 'cards.txt'), tr(option.get('file_filter', 'Texto (*.txt);;Todos (*)')))
        if not path:
            return
        suffix = option.get('suffix', '')
        if suffix and (not path.lower().endswith(suffix.lower())):
            path += suffix
        try:
            Path(path).write_text(option.get('content', ''), encoding='utf-8', newline='\n')
        except OSError as error:
            show_warning(self, 'Could not export', str(error))
            return
        self.saved_path = Path(path)
        self.result_action = 'save'
        self.accept()

class InventoryPrintingDialog(QDialog):
    """Find an exact catalog printing to correct one inventory line."""

    def __init__(self, store, finish, parent=None):
        super().__init__(parent)
        self.store = store
        self.finish = finish
        self.card_id = None
        self.setWindowTitle('Correct inventory printing')
        self.resize(620, 500)
        root = QVBoxLayout(self)
        root.addWidget(QLabel('Search for and select the correct printing. Quantity and finish will be preserved.'))
        self.search = QLineEdit()
        self.search.setPlaceholderText('Card name…')
        root.addWidget(self.search)
        self.results = QListWidget()
        root.addWidget(self.results, 1)
        self.status = QLabel('Enter a name to search the catalog.')
        root.addWidget(self.status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText('Use printing')
        buttons.accepted.connect(self._accept_selection)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(220)
        self.search_timer.timeout.connect(self._search)
        self.search.textChanged.connect(lambda: self.search_timer.start())
        self.results.itemDoubleClicked.connect(lambda _item: self._accept_selection())
        translate_tree(self)

    def _search(self):
        query = self.search.text().strip()
        self.results.clear()
        if not query:
            self.status.setText(tr('Enter a name to search the catalog.'))
            return
        rows = self.store.search_cards(query, limit=150, finish=self.finish)
        for row in rows:
            display = row['display_name'] or row['name']
            item = QListWidgetItem(f'{display}  ·  {row['set_code']} #{row['collector_number']}  ·  {row['lang'] or '—'}')
            item.setData(Qt.ItemDataRole.UserRole, row['card_id'])
            self.results.addItem(item)
        self.status.setText(f'{len(rows)} {tr('printings found')}' if rows else tr('No printings found.'))

    def _accept_selection(self):
        item = self.results.currentItem()
        if item:
            self.card_id = item.data(Qt.ItemDataRole.UserRole)
            self.accept()
